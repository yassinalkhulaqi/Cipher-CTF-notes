from __future__ import annotations

import importlib.util
import itertools
import re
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


def test_resolver_maps_root_readme_to_index() -> None:
    resolver = docs_site._resolver_for(Path("GUIDE.md"))
    assert resolver("README.md") == "index.html"
    assert resolver("README.md#install") == "index.html#install"


def test_extract_toc_keeps_h2_and_h3_in_order() -> None:
    body = docs_site.render_markdown(
        "# Title\n\n## First step\n\n### Detail `code`\n\n#### Too deep\n\n## Second\n"
    )
    entries = docs_site.extract_toc(body)
    assert [(entry.level, entry.anchor, entry.label) for entry in entries] == [
        (2, "first-step", "First step"),
        (3, "detail-code", "Detail code"),
        (2, "second", "Second"),
    ]


def test_extract_toc_strips_inline_markup_from_labels() -> None:
    body = docs_site.render_markdown("## **Bold** [link](https://e.x) & more\n")
    entries = docs_site.extract_toc(body)
    assert [entry.label for entry in entries] == ["Bold link & more"]


def test_render_toc_is_empty_without_entries() -> None:
    assert docs_site.render_toc([]) == ""


def test_render_toc_links_entries_with_level_classes() -> None:
    entries = [docs_site.TocEntry(2, "one", "One"), docs_site.TocEntry(3, "two", "Two <x>")]
    rendered = docs_site.render_toc(entries)
    assert 'aria-label="On this page"' in rendered
    assert '<li class="toc-h2"><a href="#one">One</a></li>' in rendered
    assert '<li class="toc-h3"><a href="#two">Two &lt;x&gt;</a></li>' in rendered


def test_place_toc_follows_the_first_h1() -> None:
    body = '<h1 id="t">T</h1>\n<p>x</p>'
    assert docs_site.place_toc(body, "<nav>TOC</nav>") == (
        '<h1 id="t">T</h1>\n<nav>TOC</nav>\n<p>x</p>'
    )
    assert docs_site.place_toc("<p>x</p>", "<nav>TOC</nav>") == "<nav>TOC</nav>\n<p>x</p>"
    assert docs_site.place_toc("<p>x</p>", "") == "<p>x</p>"


def test_add_heading_permalinks_only_touches_h2_to_h6() -> None:
    body = docs_site.render_markdown("# Title\n\n## Section\n\n### Deep\n")
    linked = docs_site.add_heading_permalinks(body)
    assert '<h1 id="title">Title</h1>' in linked
    assert '<a class="permalink" href="#section" aria-label="Permalink to Section">#</a>' in linked
    assert linked.count('class="permalink"') == 2


def test_build_breadcrumbs_marks_the_trail(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n", "utf-8")
    documents = {document.key: document for document in docs_site.collect_documents(docs, readme)}
    index = docs_site.build_breadcrumbs(documents["index"])
    assert '<li aria-current="page">Docs</li>' in index
    assert 'href="index.html"' not in index
    nested = docs_site.build_breadcrumbs(documents["v6-notes"])
    assert '<li><a href="index.html">Docs</a></li>' in nested
    assert "<li>v6</li>" in nested
    assert '<li aria-current="page">Notes</li>' in nested
    overview = docs_site.build_breadcrumbs(documents["guide"])
    assert "<li>Overview</li>" not in overview


def test_neighbours_follow_sidebar_order(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    documents = docs_site.collect_documents(docs, None)
    by_key = {document.key: document for document in documents}
    assert docs_site.neighbours(documents, "guide") == (None, by_key["v6-notes"])
    assert docs_site.neighbours(documents, "v6-notes") == (by_key["guide"], None)
    assert docs_site.neighbours(documents, "missing") == (None, None)


def test_neighbours_match_the_sidebar_sequence(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n", "utf-8")
    documents = docs_site.collect_documents(docs, readme)
    nav = docs_site.build_nav(documents, "")
    slugs = re.findall(r'href="([^"]+)"', nav)
    by_slug = {document.slug: document for document in documents}
    assert len(slugs) == len(documents)
    for current_slug, next_slug in itertools.pairwise(slugs):
        _, following = docs_site.neighbours(documents, by_slug[current_slug].key)
        assert following == by_slug[next_slug]


def test_render_pager_handles_edges(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    documents = docs_site.collect_documents(docs, None)
    first = docs_site.render_pager(documents, "guide")
    assert 'rel="next"' in first
    assert 'rel="prev"' not in first
    last = docs_site.render_pager(documents, "v6-notes")
    assert 'rel="prev"' in last
    assert 'rel="next"' not in last
    assert docs_site.render_pager(documents, "missing") == ""


def test_render_pager_shows_both_links_in_the_middle(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n", "utf-8")
    documents = docs_site.collect_documents(docs, readme)
    middle = docs_site.render_pager(documents, "index")
    assert 'rel="prev"' in middle
    assert 'rel="next"' in middle


def test_build_snippet_returns_context_around_the_match() -> None:
    snippet = docs_site.build_snippet("alpha beta gamma delta epsilon zeta", "gamma", radius=6)
    assert "gamma" in snippet
    assert snippet.startswith("…")
    assert snippet.endswith("…")
    assert "alpha" not in snippet


def test_build_snippet_is_case_insensitive_and_empty_on_miss() -> None:
    assert "Gamma" in docs_site.build_snippet("xx Gamma yy", "gamma")
    assert docs_site.build_snippet("nothing here", "absent") == ""
    assert docs_site.build_snippet("anything", "   ") == ""


def test_build_snippet_caps_long_excerpts() -> None:
    text = "a" * 100 + "needle" + "b" * 100
    snippet = docs_site.build_snippet(text, "needle", radius=90, limit=40)
    assert len(snippet) <= 40
    assert snippet.endswith("…")


def test_not_found_document_links_back_to_index() -> None:
    document = docs_site.not_found_document()
    assert document.slug == "404.html"
    assert document.title == "Page not found"
    assert 'href="index.html"' in document.body


def test_render_page_includes_navigation_and_accessibility_hooks() -> None:
    document = docs_site.Document(
        key="guide",
        title="Guide",
        group="Overview",
        slug="guide.html",
        body=docs_site.render_markdown("# Guide\n\n## Section\n"),
        text="Guide Section",
    )
    page = docs_site.render_page(document, [document], docs_site.build_nav([document], "guide"))
    assert '<a class="skip-link" href="#content">Skip to content</a>' in page
    assert 'aria-expanded="false"' in page
    assert 'aria-controls="sidebar-content"' in page
    assert '<main id="content" tabindex="-1">' in page
    assert 'class="breadcrumbs"' in page
    assert 'class="toc"' in page
    assert page.index('class="toc"') > page.index("<h1")
    assert 'href="#section"' in page
    assert 'class="permalink"' in page
    assert "navigator.clipboard" in page


def test_site_assets_cover_print_motion_and_keyboard_support() -> None:
    assert "@media print" in docs_site.SITE_CSS
    assert "prefers-reduced-motion: reduce" in docs_site.SITE_CSS
    assert 'event.key === "/"' in docs_site.SEARCH_JS
    assert 'event.key === "Escape"' in docs_site.SEARCH_JS
    assert "appendSnippet" in docs_site.SEARCH_JS
    assert "MAX_RESULTS = 10" in docs_site.SEARCH_JS
    assert "innerHTML" not in docs_site.SEARCH_JS


def test_generate_site_writes_a_404_page(tmp_path: Path) -> None:
    docs = make_docs(tmp_path)
    readme = tmp_path / "README.md"
    readme.write_text("# Home\n", "utf-8")
    written = docs_site.generate_site(tmp_path / "out", docs, readme)
    names = [path.name for path in written]
    assert "404.html" in names
    page = (tmp_path / "out" / "404.html").read_text("utf-8")
    assert "<title>Page not found · RedScribe docs</title>" in page
    assert 'href="index.html"' in page
    assert 'class="pager"' not in page
