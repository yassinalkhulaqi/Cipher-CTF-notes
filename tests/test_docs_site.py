from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("docs_site", ROOT / "scripts" / "docs_site.py")
assert _SPEC is not None
assert _SPEC.loader is not None
docs_site = importlib.util.module_from_spec(_SPEC)
sys.modules["docs_site"] = docs_site
_SPEC.loader.exec_module(docs_site)


def make_docs(tmp_path: Path) -> Path:
    docs = tmp_path / "docs"
    (docs / "v6").mkdir(parents=True)
    (docs / "GUIDE.md").write_text("# Guide\n\nSee [the v6 notes](v6/notes.md).\n", "utf-8")
    (docs / "v6" / "notes.md").write_text("# Notes\n\n```python\nprint('<hi>')\n```\n", "utf-8")
    return docs


def test_slugify_is_stable_and_safe() -> None:
    assert docs_site.slugify("Hello, World!") == "hello-world"
    assert docs_site.slugify("  v6_MASTER  plan ") == "v6-master-plan"
    assert docs_site.slugify("***") == "section"


def test_render_inline_escapes_html_and_keeps_code_verbatim() -> None:
    rendered = docs_site.render_inline("a <b> **bold** `x < y` [l](https://e.x)")
    assert "&lt;b&gt;" in rendered
    assert "<b>" not in rendered
    assert "<strong>bold</strong>" in rendered
    assert "<code>x &lt; y</code>" in rendered
    assert '<a href="https://e.x">l</a>' in rendered


def test_render_inline_does_not_format_inside_code() -> None:
    rendered = docs_site.render_inline("`**not bold**`")
    assert rendered == "<code>**not bold**</code>"


def test_render_markdown_headings_lists_and_tables() -> None:
    source = "# Title\n\n- one\n- two\n\n| a | b |\n| --- | --- |\n| 1 | 2 |\n"
    rendered = docs_site.render_markdown(source)
    assert '<h1 id="title">Title</h1>' in rendered
    assert "<ul>" in rendered
    assert "<li>one</li>" in rendered
    assert "<table>" in rendered
    assert "<th>a</th>" in rendered
    assert "<td>2</td>" in rendered


def test_render_markdown_fences_escape_code() -> None:
    rendered = docs_site.render_markdown("```python\nprint('<x>')\n```\n")
    assert '<pre><code class="language-python">' in rendered
    assert "print('&lt;x&gt;')" in rendered
    assert "<x>" not in rendered


def test_render_markdown_blockquote_and_hr() -> None:
    rendered = docs_site.render_markdown("> quoted\n\n---\n")
    assert "<blockquote><p>quoted</p></blockquote>" in rendered
    assert "<hr />" in rendered


def test_render_markdown_passes_through_trusted_block_html() -> None:
    rendered = docs_site.render_markdown('<div align="center">\n\n# Hi\n')
    assert '<div align="center">' in rendered
    assert '<h1 id="hi">Hi</h1>' in rendered


def test_render_markdown_escapes_unknown_block_html() -> None:
    rendered = docs_site.render_markdown("<script>alert(1)</script>\n")
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered


def test_strip_markdown_removes_markup() -> None:
    text = docs_site.strip_markdown("# Title\n\n**bold** [link](x.md) `code`\n")
    assert "#" not in text
    assert "**" not in text
    assert "link" in text
    assert "code" in text


def test_internal_links_are_rewritten_to_html() -> None:
    resolver = docs_site._resolver_for(Path("GUIDE.md"))
    assert resolver("v6/notes.md") == "v6-notes.html"
    assert resolver("https://example.com/x.md") == "https://example.com/x.md"
    assert resolver("v6/notes.md#section") == "v6-notes.html#section"
    assert docs_site._resolver_for(Path("v6/notes.md"))("other.md") == "v6-other.html"


def test_collect_documents_groups_and_sorts(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n\nWelcome.\n", "utf-8")
    documents = docs_site.collect_documents(docs, readme)
    assert [document.key for document in documents] == ["guide", "index", "v6-notes"]
    assert documents[0].group == "Overview"
    assert documents[1].group == "Overview"
    assert documents[2].group == "v6"
    assert documents[2].title == "Notes"


def test_build_nav_marks_the_active_page(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    documents = docs_site.collect_documents(docs, None)
    nav = docs_site.build_nav(documents, "v6-notes")
    assert "<h2>V6</h2>" in nav
    assert 'class="active"' in nav
    assert nav.count('class="active"') == 1


def test_generate_site_writes_pages_assets_and_is_deterministic(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n", "utf-8")
    first = docs_site.generate_site(tmp_path / "out1", docs, readme, demo=True)
    second = docs_site.generate_site(tmp_path / "out2", docs, readme, demo=True)
    names = sorted(path.name for path in first)
    assert names == sorted(path.name for path in second)
    assert "index.html" in names
    assert "demo.html" in names
    assert "site.css" in names
    assert "search.js" in names
    assert "search-index.js" in names
    for name in names:
        assert (tmp_path / "out1" / name).read_bytes() == (tmp_path / "out2" / name).read_bytes()
    index = (tmp_path / "out1" / "index.html").read_text("utf-8")
    assert "<title>Home · RedScribe docs</title>" in index
    assert "search-index.js" in index


def test_search_index_contains_titles_and_slugs(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    documents = docs_site.collect_documents(docs, None)
    payload = docs_site.build_search_index(documents)
    assert payload.startswith("window.REDSCRIBE_SEARCH = ")
    assert '"slug":"v6-notes.html"' in payload
    assert '"title":"Guide"' in payload


def test_main_reports_written_files(tmp_path: Path, capsys) -> None:
    output = tmp_path / "site"
    code = docs_site.main(["--output", str(output), "--demo"])
    assert code == 0
    captured = capsys.readouterr().out
    assert "wrote" in captured
    assert "index.html" in captured
    assert (output / "demo.html").is_file()
