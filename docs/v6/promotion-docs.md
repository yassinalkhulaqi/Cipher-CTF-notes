# RedScribe v6 - Promotion & documentation

This branch is the story half of the v6 program. It ships the README that
describes the product as it stands after twenty-four delivery branches, a
dependency-free documentation site generator with an accessible offline reading
experience, and a demo tour so the project can be shown, not just described.

## Intent

A security notebook earns trust by being inspectable. The promotion artifacts
follow the same rule as the product: everything is local, deterministic, and
free of external assets. The docs site is generated from the Markdown already in
`docs/`; no content is duplicated, no CDN is referenced, and the output is a
folder of static files you can open from disk. GitHub Pages publishes the same
bytes, but nothing in a page depends on being served over the network.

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
   marker, breadcrumbs, previous/next links in sidebar order, and a pre-built
   `search-index.js` so client-side search works from `file://` without `fetch`
   or a server.
4. **Site shell** - one semantic HTML page per document, a responsive layout,
   and a stylesheet that follows `prefers-color-scheme` with warm light and
   graphite dark palettes.

The generated pages add:

- An "On this page" table of contents built from the rendered `h2`/`h3`
  headings, with a permalink anchor on every `h2`-`h6`.
- A breadcrumb trail (Docs / group / page) and previous/next pager links.
- Copy-to-clipboard buttons on every code block, added by inline JavaScript
  with a `document.execCommand` fallback for `file://` contexts.
- Search improvements: `/` focuses the search field, Escape blurs it, and each
  result shows a capped snippet of the matching text with the query highlighted.
  Results are built with DOM text nodes, so indexed content is never parsed as
  HTML.
- Accessibility: a skip-to-content link, a mobile sidebar toggle with
  `aria-expanded`/`aria-controls`, labelled navigation landmarks, and a live
  region for search results.
- A print stylesheet (chrome hidden, code wrapped) and a
  `prefers-reduced-motion` override, plus a generated `404.html` that links
  back to the index.

Usage:

```bash
python3 scripts/docs_site.py --output docs/site
python3 scripts/docs_site.py --demo --open
```

`--demo` adds a demo tour page (quick start plus the offline demo vault), and
`--open` opens the generated index in the default browser.

### GitHub Pages deployment

`.github/workflows/pages.yml` builds the site with
`python3 scripts/docs_site.py --output _site` and deploys it with
`actions/configure-pages`, `actions/upload-pages-artifact`, and
`actions/deploy-pages`. It runs on pushes to `main` and on manual
`workflow_dispatch`, uses a `pages` concurrency group, and requests only
`contents: read`, `pages: write`, and `id-token: write`.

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
6. Internal `.md` links are rewritten to the generated `.html` pages, and the
   root `README.md` maps to `index.html`.
7. The generator never writes outside its output directory.
8. Search results and snippets are assembled from DOM text nodes, never from
   indexed HTML, so vault content cannot inject markup into the page.
9. Keyboard access is complete: `/` focuses search, Escape blurs it, and every
   interactive control is a real, focusable element.

## Files

| Path | Purpose |
| --- | --- |
| `README.md` | Product guide for the post-v6 project |
| `scripts/docs_site.py` | Deterministic offline docs site generator |
| `tests/test_docs_site.py` | Unit and end-to-end tests for the generator |
| `.github/workflows/pages.yml` | Builds and deploys the site to GitHub Pages |
| `docs/v6/promotion-docs.md` | This document |
| `CHANGELOG.md` | v6 promotion entry |
