# RedScribe v6 - Promotion & documentation

This branch is the story half of the v6 program. It ships the README that
describes the product as it stands after twenty-four delivery branches, a
dependency-free documentation site generator, and a demo tour so the project can
be shown, not just described.

## Intent

A security notebook earns trust by being inspectable. The promotion artifacts
follow the same rule as the product: everything is local, deterministic, and
free of external assets. The docs site is generated from the Markdown already in
`docs/`; no content is duplicated, no CDN is referenced, and the output is a
folder of static files you can open from disk.

## Deliverables

### README.md

The README is rewritten as the product guide: what RedScribe is, why it exists,
the feature highlights grouped by workflow, install and quick start, shortcuts,
the complete v6 branch table, architecture, development gates, and the
documentation map. It links only to files in this repository.

### scripts/docs_site.py

A standard-library static site generator with four parts:

1. **Markdown subset renderer** - headings with anchors, paragraphs, ordered and
   unordered lists, blockquotes, horizontal rules, fenced code with language
   classes, pipe tables, and inline code, bold, italic, strikethrough, and links.
   Code spans are protected before anything else; all other text is HTML-escaped
   before markup is applied. Raw block HTML passes through only for a small
   allow-list of trusted layout tags.
2. **Document collection** - walks `docs/**/*.md` plus `README.md` (rendered as
   the landing page), groups by top-level directory, and sorts deterministically.
3. **Navigation and search** - a grouped sidebar per page, an active-page
   marker, and a pre-built `search-index.js` so client-side search works from
   `file://` without `fetch` or a server.
4. **Site shell** - one semantic HTML page per document, a responsive layout,
   and a stylesheet that follows `prefers-color-scheme` with warm light and
   graphite dark palettes.

Usage:

```bash
python3 scripts/docs_site.py --output docs/site
python3 scripts/docs_site.py --demo --open
```

`--demo` adds a demo tour page (quick start plus the offline demo vault), and
`--open` opens the generated index in the default browser.

### Demo tour

The RedScribe application already ships `python3 -m redscribe --demo`, which
loads a demo vault. The docs site mirrors that path on a `demo.html` page so a
reader can go from the README to a running demo in two commands.

## Invariants

1. Generation is deterministic: the same sources produce byte-identical output.
2. No output references a remote asset; the site works fully offline.
3. Code spans and fenced code are escaped and never interpreted as markup.
4. Raw HTML passthrough is limited to an allow-list of block tags.
5. Every document appears exactly once in the sidebar and the search index.
6. Internal `.md` links are rewritten to the generated `.html` pages.
7. The generator never writes outside its output directory.

## Files

| Path | Purpose |
| --- | --- |
| `README.md` | Product guide for the post-v6 project |
| `scripts/docs_site.py` | Deterministic offline docs site generator |
| `tests/test_docs_site.py` | Unit and end-to-end tests for the generator |
| `docs/v6/promotion-docs.md` | This document |
| `CHANGELOG.md` | v6 promotion entry |
