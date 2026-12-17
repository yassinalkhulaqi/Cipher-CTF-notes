#!/usr/bin/env python3
"""Generate the offline RedScribe documentation site.

The generator is dependency-free: it walks ``docs/**/*.md`` (plus the root
``README.md`` as the landing page), renders a deliberately small Markdown
subset to escaped HTML, and writes a static site with a grouped sidebar,
client-side search over a pre-built index, and a system-aware theme.

All output is deterministic: documents are sorted, slugs are stable, and no
timestamps are embedded, so regenerating the same sources yields identical
bytes and the result can be committed or diffed.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
README = ROOT / "README.md"

#: Raw HTML tags passed through verbatim as block lines (trusted local docs).
RAW_BLOCK_TAGS = frozenset(
    {
        "a",
        "br",
        "details",
        "div",
        "em",
        "h1",
        "h2",
        "h3",
        "img",
        "p",
        "span",
        "strong",
        "summary",
        "sub",
        "sup",
    }
)

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_UL_ITEM = re.compile(r"^\s{0,3}[-*+]\s+(.*)$")
_OL_ITEM = re.compile(r"^\s{0,3}(\d+)[.)]\s+(.*)$")
_FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([A-Za-z0-9_+-]*)\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
_HTML_BLOCK = re.compile(r"^\s*</?([A-Za-z][A-Za-z0-9]*)\b[^>]*>\s*$")
_INLINE_CODE = re.compile(r"`([^`]+)`")
_LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
_STRIKE = re.compile(r"~~(.+?)~~")
_WORD = re.compile(r"[A-Za-z0-9_]+")
_TAG = re.compile(r"<[^>]+>")
_TOC_HEADING = re.compile(r"<h([23]) id=\"([^\"]+)\">(.*?)</h\1>", re.DOTALL)
_HEADING_HTML = re.compile(r"<h([2-6]) id=\"([^\"]+)\">(.*?)</h\1>", re.DOTALL)


def slugify(text: str) -> str:
    """Return a stable lowercase slug for a heading or file name."""
    lowered = text.strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", lowered).strip("-")
    return slug or "section"


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def render_inline(text: str, link_for: LinkResolver | None = None) -> str:
    """Render inline Markdown to escaped HTML.

    Code spans are protected first so their contents are never interpreted as
    emphasis or links; everything else is escaped before markup is applied.
    """
    spans: list[str] = []

    def hold_code(match: re.Match[str]) -> str:
        spans.append(f"<code>{_escape(match.group(1))}</code>")
        return f"\x00{len(spans) - 1}\x00"

    held = _INLINE_CODE.sub(hold_code, text)
    escaped = _escape(held)

    def link(match: re.Match[str]) -> str:
        label = match.group(1)
        target = match.group(2)
        title = match.group(3)
        if link_for is not None:
            target = link_for(target)
        attrs = f' title="{html.escape(title, quote=True)}"' if title else ""
        return f'<a href="{html.escape(target, quote=True)}"{attrs}>{label}</a>'

    escaped = _LINK.sub(link, escaped)
    escaped = _BOLD.sub(r"<strong>\1</strong>", escaped)
    escaped = _STRIKE.sub(r"<del>\1</del>", escaped)
    escaped = _ITALIC.sub(r"<em>\1</em>", escaped)
    for index, span in enumerate(spans):
        escaped = escaped.replace(f"\x00{index}\x00", span)
    return escaped


LinkResolver = Callable[[str], str]


def _split_row(line: str) -> list[str]:
    stripped = line.strip().strip("|")
    return [cell.strip() for cell in stripped.split("|")]


def _render_table(lines: Sequence[str], link_for: LinkResolver | None) -> str:
    header = _split_row(lines[0])
    rows = [_split_row(line) for line in lines[2:]]
    parts = ["<table>", "<thead>", "<tr>"]
    parts.extend(f"<th>{render_inline(cell, link_for)}</th>" for cell in header)
    parts.extend(["</tr>", "</thead>", "<tbody>"])
    for row in rows:
        parts.append("<tr>")
        cells = row + [""] * (len(header) - len(row))
        parts.extend(f"<td>{render_inline(cell, link_for)}</td>" for cell in cells)
        parts.append("</tr>")
    parts.extend(["</tbody>", "</table>"])
    return "\n".join(parts)


def _is_table(lines: Sequence[str], index: int) -> bool:
    return (
        index + 1 < len(lines) and "|" in lines[index] and bool(_TABLE_SEP.match(lines[index + 1]))
    )


def render_markdown(source: str, link_for: LinkResolver | None = None) -> str:
    """Render the supported Markdown subset to HTML."""
    lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue

        fence = _FENCE.match(line)
        if fence:
            marker = fence.group(1)
            language = fence.group(2)
            body: list[str] = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith(marker):
                body.append(lines[index])
                index += 1
            index += 1
            code = _escape("\n".join(body))
            class_attr = f' class="language-{html.escape(language)}"' if language else ""
            out.append(f"<pre><code{class_attr}>{code}</code></pre>")
            continue

        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2)
            anchor = slugify(title)
            out.append(f'<h{level} id="{anchor}">{render_inline(title, link_for)}</h{level}>')
            index += 1
            continue

        if line.strip() in {"---", "***", "___"}:
            out.append("<hr />")
            index += 1
            continue

        raw = _HTML_BLOCK.match(line)
        if raw and raw.group(1).lower() in RAW_BLOCK_TAGS:
            out.append(line)
            index += 1
            continue

        if _is_table(lines, index):
            block = [line, lines[index + 1]]
            index += 2
            while index < len(lines) and "|" in lines[index] and lines[index].strip():
                block.append(lines[index])
                index += 1
            out.append(_render_table(block, link_for))
            continue

        ordered = bool(_OL_ITEM.match(line))
        if _UL_ITEM.match(line) or ordered or line.lstrip().startswith("> "):
            tag = "ol" if ordered else "ul" if _UL_ITEM.match(line) else "blockquote"
            items: list[str] = []
            while index < len(lines) and lines[index].strip():
                current = lines[index]
                if tag == "blockquote":
                    if not current.lstrip().startswith(">"):
                        break
                    items.append(current.lstrip()[1:].strip())
                else:
                    match = (_OL_ITEM if ordered else _UL_ITEM).match(current)
                    if not match:
                        break
                    items.append(match.group(2) if ordered else match.group(1))
                index += 1
            if tag == "blockquote":
                inner = " ".join(item for item in items if item)
                out.append(f"<blockquote><p>{render_inline(inner, link_for)}</p></blockquote>")
            else:
                out.append(f"<{tag}>")
                out.extend(f"<li>{render_inline(item, link_for)}</li>" for item in items)
                out.append(f"</{tag}>")
            continue

        paragraph: list[str] = []
        while index < len(lines):
            current = lines[index]
            if not current.strip():
                break
            if _HEADING.match(current) or _FENCE.match(current) or _is_table(lines, index):
                break
            if _UL_ITEM.match(current) or _OL_ITEM.match(current):
                break
            if current.lstrip().startswith("> "):
                break
            paragraph.append(current.strip())
            index += 1
        out.append(f"<p>{render_inline(' '.join(paragraph), link_for)}</p>")

    return "\n".join(out)


def strip_markdown(source: str) -> str:
    """Return a plain-text projection used for the search index."""
    text = _FENCE.sub(" ", source)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = _LINK.sub(r"\1", text)
    text = re.sub(r"[#>*_~|\-]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def build_snippet(text: str, query: str, radius: int = 48, limit: int = 160) -> str:
    """Return a short plain-text excerpt around the first query match.

    Matching is case-insensitive; the excerpt keeps ``radius`` characters on
    each side of the match, gains ellipses where it was cut, and is capped at
    ``limit`` characters. An empty query or a miss yields an empty string.
    """
    needle = query.strip()
    if not needle:
        return ""
    index = text.lower().find(needle.lower())
    if index < 0:
        return ""
    start = max(0, index - radius)
    end = min(len(text), index + len(needle) + radius)
    snippet = text[start:end]
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    if len(snippet) > limit:
        snippet = snippet[: limit - 1].rstrip() + "…"
    return snippet


@dataclass(frozen=True, slots=True)
class Document:
    """One rendered Markdown source."""

    key: str
    title: str
    group: str
    slug: str
    body: str
    text: str

    @property
    def order(self) -> tuple[int, str, str]:
        return (0 if self.group == "Overview" else 1, self.group.lower(), self.title.lower())


def title_of(source: str, fallback: str) -> str:
    """Return the first level-one heading, else the fallback label."""
    for line in source.splitlines():
        match = _HEADING.match(line)
        if match and len(match.group(1)) == 1:
            return match.group(2)
    return fallback


@dataclass(frozen=True, slots=True)
class TocEntry:
    """One level-two or level-three heading of a rendered document."""

    level: int
    anchor: str
    label: str


def _plain_text(fragment: str) -> str:
    text = html.unescape(_TAG.sub("", fragment))
    return re.sub(r"\s+", " ", text).strip()


def extract_toc(body: str) -> list[TocEntry]:
    """Collect the h2/h3 headings of rendered HTML, in document order."""
    entries: list[TocEntry] = []
    for match in _TOC_HEADING.finditer(body):
        label = _plain_text(match.group(3))
        if label:
            entries.append(TocEntry(level=int(match.group(1)), anchor=match.group(2), label=label))
    return entries


def render_toc(entries: Sequence[TocEntry]) -> str:
    """Render "On this page" navigation, or nothing when there is no heading."""
    if not entries:
        return ""
    parts = ['<nav class="toc" aria-label="On this page">', "<h2>On this page</h2>", "<ul>"]
    for entry in entries:
        anchor = html.escape(entry.anchor, quote=True)
        parts.append(
            f'<li class="toc-h{entry.level}"><a href="#{anchor}">{_escape(entry.label)}</a></li>'
        )
    parts.append("</ul>")
    parts.append("</nav>")
    return "\n".join(parts)


def place_toc(body: str, toc: str) -> str:
    """Insert the TOC right after the first h1, or at the top when there is none."""
    if not toc:
        return body
    closing = body.find("</h1>")
    if closing < 0:
        return f"{toc}\n{body}"
    split = closing + len("</h1>")
    return f"{body[:split]}\n{toc}{body[split:]}"


def add_heading_permalinks(body: str) -> str:
    """Append a self-link permalink to every rendered h2-h6 heading."""

    def permalink(match: re.Match[str]) -> str:
        level, anchor, inner = match.group(1), match.group(2), match.group(3)
        label = html.escape(_plain_text(inner) or anchor, quote=True)
        link = f'<a class="permalink" href="#{anchor}" aria-label="Permalink to {label}">#</a>'
        return f'<h{level} id="{anchor}">{inner}{link}</h{level}>'

    return _HEADING_HTML.sub(permalink, body)


def build_breadcrumbs(document: Document) -> str:
    """Render the breadcrumb trail for one document."""
    items: list[str] = []
    if document.key == "index":
        items.append('<li aria-current="page">Docs</li>')
    else:
        items.append('<li><a href="index.html">Docs</a></li>')
        if document.group not in {"", "Overview"}:
            items.append(f"<li>{_escape(document.group)}</li>")
        items.append(f'<li aria-current="page">{_escape(document.title)}</li>')
    return '<nav class="breadcrumbs" aria-label="Breadcrumb"><ol>' + "".join(items) + "</ol></nav>"


def neighbours(documents: Sequence[Document], key: str) -> tuple[Document | None, Document | None]:
    """Return the previous and next documents in sidebar order for ``key``."""
    ordered = sorted(documents, key=lambda document: document.order)
    for index, document in enumerate(ordered):
        if document.key == key:
            previous = ordered[index - 1] if index > 0 else None
            following = ordered[index + 1] if index + 1 < len(ordered) else None
            return previous, following
    return None, None


def render_pager(documents: Sequence[Document], key: str) -> str:
    """Render previous/next links in sidebar order, or nothing at the edges."""
    previous, following = neighbours(documents, key)
    if previous is None and following is None:
        return ""
    parts = ['<nav class="pager" aria-label="Previous and next pages">']
    if previous is not None:
        parts.append(
            f'<a class="previous" rel="prev" href="{previous.slug}">'
            f"<span>Previous</span>&larr; {_escape(previous.title)}</a>"
        )
    if following is not None:
        parts.append(
            f'<a class="next" rel="next" href="{following.slug}">'
            f"<span>Next</span>{_escape(following.title)} &rarr;</a>"
        )
    parts.append("</nav>")
    return "\n".join(parts)


def _resolver_for(relative: Path) -> LinkResolver:
    def resolve(target: str) -> str:
        if target.startswith(("http://", "https://", "mailto:", "#")):
            return target
        path_part, _, fragment = target.partition("#")
        if not path_part.endswith(".md"):
            return target
        candidate = (DOCS / relative.parent / path_part).resolve()
        try:
            rel = candidate.relative_to(DOCS.resolve())
        except ValueError:
            return target
        suffix = f"#{fragment}" if fragment else ""
        if rel == Path("README.md"):
            return f"index.html{suffix}"
        return f"{slugify(str(rel.with_suffix('')))}.html{suffix}"

    return resolve


def collect_documents(docs_root: Path = DOCS, readme: Path | None = README) -> list[Document]:
    """Collect and render every Markdown document, sorted deterministically."""
    documents: list[Document] = []
    sources: list[tuple[Path, Path, str]] = []
    if readme is not None and readme.is_file():
        sources.append((readme, Path("README.md"), "Overview"))
    for path in sorted(docs_root.rglob("*.md")):
        relative = path.relative_to(docs_root)
        group = "Overview" if len(relative.parts) == 1 else relative.parts[0]
        sources.append((path, relative, group))

    for path, relative, group in sources:
        source = path.read_text(encoding="utf-8")
        key = "index" if relative.name == "README.md" else slugify(str(relative.with_suffix("")))
        title = title_of(source, relative.stem.replace("_", " ").replace("-", " ").title())
        documents.append(
            Document(
                key=key,
                title=title,
                group=group,
                slug=f"{key}.html",
                body=render_markdown(source, _resolver_for(relative)),
                text=strip_markdown(source),
            )
        )
    return sorted(documents, key=lambda document: document.order)


SITE_CSS = """
:root {
  color-scheme: light dark;
  --bg: #faf8f4; --surface: #ffffff; --text: #1d1b17; --muted: #6b665d;
  --accent: #b4532a; --border: #e6e0d6; --code: #f2ede4;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14130f; --surface: #1c1a16; --text: #ece7dc; --muted: #a49d90;
    --accent: #e08a5f; --border: #2d2a24; --code: #232019;
  }
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.65 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.skip-link {
  position: absolute; left: -9999px; top: 0; z-index: 20;
  background: var(--surface); color: var(--text); padding: 10px 14px;
  border: 1px solid var(--border); border-radius: 0 0 8px 0;
}
.skip-link:focus { left: 0; }
.layout { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: 100vh; }
nav.sidebar {
  border-right: 1px solid var(--border); background: var(--surface);
  padding: 20px 16px; position: sticky; top: 0; height: 100vh; overflow-y: auto;
}
.sidebar-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
nav.sidebar h1 { font-size: 18px; margin: 0; }
.sidebar-toggle {
  display: none; font: inherit; font-size: 13px; padding: 5px 10px;
  border: 1px solid var(--border); border-radius: 8px;
  background: var(--bg); color: var(--text); cursor: pointer;
}
nav.sidebar .tag { color: var(--muted); font-size: 12px; margin: 4px 0 16px; }
nav.sidebar input {
  width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--bg); color: var(--text); font: inherit; margin-bottom: 10px;
}
nav.sidebar h2 {
  font-size: 11px; text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--muted); margin: 16px 0 6px;
}
nav.sidebar ul { list-style: none; margin: 0; padding: 0; }
nav.sidebar li a {
  display: block; padding: 3px 6px; border-radius: 6px; color: var(--text); font-size: 14px;
}
nav.sidebar li a:hover { background: var(--code); text-decoration: none; }
nav.sidebar li a.active { background: var(--code); color: var(--accent); font-weight: 600; }
.search-results { margin-bottom: 6px; }
.search-results a { display: block; font-size: 13px; padding: 5px 6px; border-radius: 6px; }
.search-results a:hover { background: var(--code); text-decoration: none; }
.search-results strong { display: block; font-weight: 600; }
.search-results .snippet {
  display: block; color: var(--muted); font-size: 12px; line-height: 1.45;
  overflow-wrap: anywhere;
}
.search-results mark { background: none; color: var(--accent); font-weight: 600; }
.search-results .empty { color: var(--muted); font-size: 12px; padding: 4px 6px; }
main { padding: 32px 48px 96px; max-width: 900px; min-width: 0; }
main h1 { font-size: 32px; margin-top: 0; }
main h2 { margin-top: 36px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }
main h3 { margin-top: 28px; }
.permalink {
  margin-left: 8px; color: var(--muted); opacity: 0; font-weight: 400;
  transition: opacity 0.15s ease;
}
h2:hover .permalink, h3:hover .permalink, .permalink:focus-visible { opacity: 1; }
.breadcrumbs ol {
  list-style: none; display: flex; flex-wrap: wrap; gap: 6px;
  margin: 0 0 20px; padding: 0; font-size: 13px; color: var(--muted);
}
.breadcrumbs li + li::before { content: "/"; margin-right: 6px; color: var(--border); }
.breadcrumbs a { color: var(--muted); }
.breadcrumbs [aria-current="page"] { color: var(--text); }
.toc {
  border: 1px solid var(--border); background: var(--surface); border-radius: 10px;
  padding: 14px 18px; margin: 20px 0; font-size: 14px;
}
.toc h2 {
  margin: 0 0 8px; font-size: 11px; text-transform: uppercase;
  letter-spacing: 0.08em; color: var(--muted); border: none; padding: 0;
}
.toc ul { margin: 0; padding-left: 18px; }
.toc li { margin: 2px 0; }
.toc li.toc-h3 { margin-left: 12px; font-size: 13px; color: var(--muted); }
pre {
  position: relative; background: var(--code); padding: 14px 16px; border-radius: 10px;
  overflow-x: auto; font-size: 13.5px; line-height: 1.5;
}
pre .copy {
  position: absolute; top: 8px; right: 8px; font: inherit; font-size: 11px;
  padding: 3px 8px; border-radius: 6px; border: 1px solid var(--border);
  background: var(--surface); color: var(--muted); cursor: pointer;
  opacity: 0; transition: opacity 0.15s ease;
}
pre:hover .copy, pre .copy:focus-visible { opacity: 1; }
code { background: var(--code); padding: 1px 5px; border-radius: 4px; font-size: 0.92em; }
pre code { padding: 0; background: none; }
table { border-collapse: collapse; width: 100%; margin: 16px 0; font-size: 14px; }
th, td {
  border: 1px solid var(--border); padding: 7px 10px; text-align: left; vertical-align: top;
}
th { background: var(--code); }
blockquote {
  border-left: 3px solid var(--accent); margin: 16px 0; padding: 4px 16px; color: var(--muted);
}
img { max-width: 100%; border-radius: 10px; }
hr { border: none; border-top: 1px solid var(--border); margin: 28px 0; }
.pager {
  display: flex; justify-content: space-between; gap: 16px; margin-top: 48px;
  padding-top: 20px; border-top: 1px solid var(--border); font-size: 14px;
}
.pager a { max-width: 48%; }
.pager .next { margin-left: auto; text-align: right; }
.pager span {
  display: block; color: var(--muted); font-size: 11px;
  text-transform: uppercase; letter-spacing: 0.06em;
}
@media (max-width: 800px) {
  .layout { grid-template-columns: 1fr; }
  nav.sidebar {
    position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border);
  }
  .sidebar-toggle { display: inline-block; }
  nav.sidebar .sidebar-content { display: none; }
  nav.sidebar .sidebar-content.open { display: block; }
  main { padding: 24px 20px 64px; }
}
@media (hover: none) {
  .permalink { opacity: 1; }
  pre .copy { opacity: 1; }
}
@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto; }
  *, *::before, *::after {
    animation-duration: 0.01ms !important; animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }
}
@media print {
  .sidebar, .skip-link, .toc, .pager, .breadcrumbs, pre .copy { display: none !important; }
  .layout { display: block; }
  main { max-width: none; padding: 0; }
  body { background: #fff; color: #000; }
  a { color: inherit; }
  pre { white-space: pre-wrap; overflow-wrap: anywhere; border: 1px solid #ccc; }
  h2, h3 { break-after: avoid; }
  table, pre, blockquote { break-inside: avoid; }
}
"""

SEARCH_JS = """
(function () {
  const input = document.getElementById("site-search");
  const results = document.getElementById("search-results");
  if (!input || !results || !window.REDSCRIBE_SEARCH) return;
  const entries = window.REDSCRIBE_SEARCH;
  const MAX_RESULTS = 10;
  const RADIUS = 48;
  const SNIPPET_LIMIT = 160;

  function appendSnippet(link, text, query) {
    const index = text.toLowerCase().indexOf(query);
    if (index < 0) return;
    const start = Math.max(0, index - RADIUS);
    let end = Math.min(text.length, index + query.length + RADIUS);
    if (end - start > SNIPPET_LIMIT) end = start + SNIPPET_LIMIT;
    const matchEnd = Math.min(index + query.length, end);
    const snippet = document.createElement("span");
    snippet.className = "snippet";
    snippet.appendChild(
      document.createTextNode((start > 0 ? "\\u2026" : "") + text.slice(start, index))
    );
    const mark = document.createElement("mark");
    mark.textContent = text.slice(index, matchEnd);
    snippet.appendChild(mark);
    snippet.appendChild(
      document.createTextNode(text.slice(matchEnd, end) + (end < text.length ? "\\u2026" : ""))
    );
    link.appendChild(snippet);
  }

  function render() {
    const raw = input.value.trim();
    const query = raw.toLowerCase();
    results.replaceChildren();
    if (query.length < 2) return;
    const matches = entries
      .filter(function (entry) {
        return (
          entry.title.toLowerCase().includes(query) ||
          entry.text.toLowerCase().includes(query)
        );
      })
      .slice(0, MAX_RESULTS);
    if (!matches.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "No matches for \\u201c" + raw.slice(0, 60) + "\\u201d";
      results.appendChild(empty);
      return;
    }
    matches.forEach(function (entry) {
      const link = document.createElement("a");
      link.href = entry.slug;
      const title = document.createElement("strong");
      title.textContent = entry.title + " \\u00b7 " + entry.group;
      link.appendChild(title);
      appendSnippet(link, entry.text, query);
      results.appendChild(link);
    });
  }

  input.addEventListener("input", render);
  document.addEventListener("keydown", function (event) {
    const target = event.target;
    const typing =
      target instanceof HTMLElement &&
      (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable);
    if (event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      input.focus();
      input.select();
    } else if (event.key === "Escape" && document.activeElement === input) {
      input.blur();
    }
  });
})();
"""

PAGE_JS = """
(function () {
  const toggle = document.getElementById("sidebar-toggle");
  const sidebar = document.getElementById("sidebar-content");
  if (toggle && sidebar) {
    toggle.addEventListener("click", function () {
      const open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      sidebar.classList.toggle("open", !open);
    });
  }
  document.querySelectorAll("pre > code").forEach(function (code) {
    const pre = code.parentElement;
    if (!pre) return;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy";
    button.textContent = "Copy";
    button.setAttribute("aria-label", "Copy code to clipboard");
    button.addEventListener("click", function () {
      const text = code.innerText;
      const settle = function (ok) {
        button.textContent = ok ? "Copied" : "Press Ctrl+C";
        window.setTimeout(function () {
          button.textContent = "Copy";
        }, 1500);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(
          function () { settle(true); },
          function () { settle(false); }
        );
      } else {
        const area = document.createElement("textarea");
        area.value = text;
        area.setAttribute("readonly", "");
        document.body.appendChild(area);
        area.select();
        let ok = false;
        try { ok = document.execCommand("copy"); } catch (error) { ok = false; }
        document.body.removeChild(area);
        settle(ok);
      }
    });
    pre.appendChild(button);
  });
})();
"""


def build_nav(documents: Iterable[Document], current: str) -> str:
    """Render the grouped sidebar for one page."""
    groups: dict[str, list[Document]] = {}
    for document in documents:
        groups.setdefault(document.group, []).append(document)
    names = sorted(groups, key=lambda name: (name != "Overview", name.lower()))
    parts: list[str] = []
    for name in names:
        label = "Overview" if name == "Overview" else name.upper()
        parts.append(f"<h2>{_escape(label)}</h2>")
        parts.append("<ul>")
        for document in sorted(groups[name], key=lambda item: item.title.lower()):
            active = ' class="active"' if document.key == current else ""
            parts.append(
                f'<li><a href="{document.slug}"{active}>{_escape(document.title)}</a></li>'
            )
        parts.append("</ul>")
    return "\n".join(parts)


def build_search_index(documents: Iterable[Document]) -> str:
    """Render the search index as an assignable JavaScript file."""
    payload = [
        {
            "slug": document.slug,
            "title": document.title,
            "group": document.group,
            "text": document.text[:8000],
        }
        for document in documents
    ]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"window.REDSCRIBE_SEARCH = {encoded};\n"


def render_page(document: Document, documents: Sequence[Document], nav: str) -> str:
    """Render one full HTML page."""
    toc = render_toc(extract_toc(document.body))
    body = place_toc(add_heading_permalinks(document.body), toc)
    breadcrumbs = build_breadcrumbs(document)
    pager = render_pager(documents, document.key)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{_escape(document.title)} · RedScribe docs</title>
<link rel="stylesheet" href="site.css" />
</head>
<body>
<a class="skip-link" href="#content">Skip to content</a>
<div class="layout">
<nav class="sidebar" aria-label="Documentation">
<div class="sidebar-head">
<h1>RedScribe</h1>
<button id="sidebar-toggle" class="sidebar-toggle" type="button"
aria-expanded="false" aria-controls="sidebar-content">Browse</button>
</div>
<div class="tag">local-first security notebook</div>
<div id="sidebar-content" class="sidebar-content">
<input id="site-search" type="search" placeholder="Search docs (/)"
aria-label="Search docs" aria-controls="search-results" />
<div id="search-results" class="search-results" role="status" aria-live="polite"></div>
{nav}
</div>
</nav>
<main id="content" tabindex="-1">
{breadcrumbs}
{body}
{pager}
</main>
</div>
<script src="search-index.js"></script>
<script src="search.js"></script>
<script>{PAGE_JS}</script>
</body>
</html>
"""


DEMO_PAGE = """# Demo tour

RedScribe runs fully offline. From a source checkout:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m redscribe --demo
```

The demo vault opens with example challenges, findings, evidence, and
engagements. Browse the v6 feature guides from the sidebar to see what each
delivery branch added, or read the program charter for the full map.
"""

NOT_FOUND_PAGE = """# Page not found

The page you asked for is not part of this documentation build. It may have
moved, or the link that brought you here may be out of date.

[Back to the documentation index](README.md)
"""


def not_found_document() -> Document:
    """Build the document backing the generated 404 page."""
    return Document(
        key="404",
        title="Page not found",
        group="Overview",
        slug="404.html",
        body=render_markdown(NOT_FOUND_PAGE, _resolver_for(Path("404.md"))),
        text=strip_markdown(NOT_FOUND_PAGE),
    )


def generate_site(
    output: Path,
    docs_root: Path = DOCS,
    readme: Path | None = README,
    demo: bool = False,
) -> list[Path]:
    """Generate the static site into ``output`` and return the written paths."""
    documents = collect_documents(docs_root, readme)
    if demo:
        demo_body = render_markdown(DEMO_PAGE)
        documents = [
            *documents,
            Document(
                key="demo",
                title="Demo tour",
                group="Overview",
                slug="demo.html",
                body=demo_body,
                text=strip_markdown(DEMO_PAGE),
            ),
        ]
        documents.sort(key=lambda document: document.order)
    output.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for document in documents:
        page = render_page(document, documents, build_nav(documents, document.key))
        target = output / document.slug
        target.write_text(page, encoding="utf-8")
        written.append(target)
    missing = not_found_document()
    missing_page = render_page(missing, documents, build_nav(documents, missing.key))
    missing_target = output / missing.slug
    missing_target.write_text(missing_page, encoding="utf-8")
    written.append(missing_target)
    assets = {
        "site.css": SITE_CSS,
        "search.js": SEARCH_JS,
        "search-index.js": build_search_index(documents),
    }
    for name, content in assets.items():
        target = output / name
        target.write_text(content, encoding="utf-8")
        written.append(target)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=DOCS / "site", help="output directory")
    parser.add_argument("--demo", action="store_true", help="include the demo tour page")
    parser.add_argument("--open", action="store_true", help="open the generated site")
    args = parser.parse_args(argv)
    written = generate_site(args.output, demo=args.demo)
    index = args.output / "index.html"
    sys.stdout.write(f"wrote {len(written)} files to {args.output}\n")
    sys.stdout.write(f"open: {index}\n")
    if args.open:
        import webbrowser

        webbrowser.open(index.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
