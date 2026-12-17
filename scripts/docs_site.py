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
body {
  margin: 0; background: var(--bg); color: var(--text);
  font: 16px/1.65 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }
.layout { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: 100vh; }
nav.sidebar {
  border-right: 1px solid var(--border); background: var(--surface);
  padding: 20px 16px; position: sticky; top: 0; height: 100vh; overflow-y: auto;
}
nav.sidebar h1 { font-size: 18px; margin: 0 0 4px; }
nav.sidebar .tag { color: var(--muted); font-size: 12px; margin-bottom: 16px; }
nav.sidebar input {
  width: 100%; padding: 8px 10px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--bg); color: var(--text); font: inherit; margin-bottom: 14px;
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
main { padding: 32px 48px 96px; max-width: 900px; }
main h1 { font-size: 32px; margin-top: 0; }
main h2 { margin-top: 36px; border-bottom: 1px solid var(--border); padding-bottom: 6px; }
main h3 { margin-top: 28px; }
pre {
  background: var(--code); padding: 14px 16px; border-radius: 10px;
  overflow-x: auto; font-size: 13.5px; line-height: 1.5;
}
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
.search-results { margin-top: 10px; }
.search-results a { display: block; font-size: 13px; padding: 4px 6px; }
@media (max-width: 800px) {
  .layout { grid-template-columns: 1fr; }
  nav.sidebar {
    position: static; height: auto; border-right: none; border-bottom: 1px solid var(--border);
  }
  main { padding: 24px 20px 64px; }
}
"""

SEARCH_JS = """
(function () {
  const input = document.getElementById("site-search");
  const results = document.getElementById("search-results");
  if (!input || !results || !window.REDSCRIBE_SEARCH) return;
  const entries = window.REDSCRIBE_SEARCH;
  input.addEventListener("input", function () {
    const query = input.value.trim().toLowerCase();
    results.innerHTML = "";
    if (query.length < 2) return;
    const matches = entries
      .filter(function (entry) {
        return (
          entry.title.toLowerCase().includes(query) ||
          entry.text.toLowerCase().includes(query)
        );
      })
      .slice(0, 10);
    matches.forEach(function (entry) {
      const link = document.createElement("a");
      link.href = entry.slug;
      link.textContent = entry.title + " · " + entry.group;
      results.appendChild(link);
    });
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
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{_escape(document.title)} · RedScribe docs</title>
<link rel="stylesheet" href="site.css" />
</head>
<body>
<div class="layout">
<nav class="sidebar">
<h1>RedScribe</h1>
<div class="tag">local-first security notebook</div>
<input id="site-search" type="search" placeholder="Search docs" aria-label="Search docs" />
<div id="search-results" class="search-results"></div>
{nav}
</nav>
<main>
{document.body}
</main>
</div>
<script src="search-index.js"></script>
<script src="search.js"></script>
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
