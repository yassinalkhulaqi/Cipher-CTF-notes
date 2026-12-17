# RedScribe v6 — Report studio (backend)

This document describes the Python half of the `dev/v6-08-report-studio`
branch. It owns the package `src/redscribe/v6/report_studio/` and the test
package `tests/v6_report_studio/`. The TypeScript client under
`frontend/src/features/v6-report-studio/` mirrors the same wire vocabulary,
measurement rules and pagination policy.

## Design rules

- No wall-clock values. Document dates are caller-supplied labels, document
  identifiers come from a monotonic integer sequence (`doc-0001`, `doc-0002`)
  and the audit log is an append-only sequence.
- Every model is a frozen slotted dataclass. Collections stored on models are
  normalized to tuples; mappings are copied on construction.
- JSON is always canonical (sorted keys, compact separators, `ensure_ascii`)
  so checksums, ETags and snapshots are reproducible across processes.
- Validators never raise from deep helpers: they accumulate structured
  `ValidationIssue(code, message, path)` values in a `ValidationReport`, and
  the service raises one `ReportStudioError` carrying every issue.
- Rendering is pure: the same document, theme and layout always produce
  byte-identical Markdown, HTML and text.

## Module map

### `types.py`

The complete value vocabulary.

**Design tokens**

- `PageSize` (`a4`, `letter`) with portrait dimensions in PostScript points,
  `PageOrientation`, `Margins(top, right, bottom, left)` and `PageLayout`
  (paper, orientation, margins, header/footer heights, running text, page
  numbers). `PageLayout.content_width_pt` and `content_height_pt` derive the
  usable text box.
- `TypeStyle(size, line_height, weight, letter_spacing)`,
  `TypographyScale` (body, heading1..3, caption, code, table),
  `ColorPalette` (validated `#rrggbb`), `SpacingScale` and `Theme`.
- `BUILTIN_THEMES`: `print-classic`, `print-mono` (monochrome, photocopy
  safe) and `print-contrast` (large type). `builtin_theme(id)` and
  `theme_ids()` expose the registry defaults.

**Blocks** (`BlockKind` discriminator, joined by the `BlockLike` protocol and
the `Block` union): `HeadingBlock`, `ParagraphBlock`, `CodeBlock`,
`TableBlock`, `ImageBlock` (placeholder metadata only: alt text, mime type,
pixel dimensions, source id), `FindingsBlock` holding `FindingSummary`
values, `QuoteBlock`, `ListBlock`, `PageBreakBlock` and `DividerBlock`.
`parse_block(mapping)` builds a typed block from its wire form; every block
has `as_dict()` and `from_dict()`.

**Documents**: `Section`, `TemplateSection`, `ReportTemplate` (declared
section slots, theme/layout defaults, widow/orphan policy, cover/TOC/appendix
flags), `CoverPage`, `ReportDocument` (identity, design choices, content and
appendix sections, metadata, revision) and `ComposedSection` (a section
resolved into the pagination flow with a `PageKind`).

**Output models**: `PlacedBlock` (a block fragment with `part`/`parts`),
`Page`, `OverflowNotice`, `TocEntry`, `Pagination` (pages, TOC, physical
section page map, capacity, total lines, overflow) and `RenderedReport` (the
three export bodies plus their pagination).

Helpers: `canonical_json`, `render_value`, `ExportFormat`, `PageKind`,
`FindingSeverity` (ordered `info < low < medium < high < critical`).

### `validation.py`

`ValidationReport` accumulates issues and exposes `issues`, `errors`, `ok`,
`first`, `codes`, `merge` and `as_dict`. Validators cover identifiers, bounded
text, margins, layouts, type styles, typography, palettes, spacing, themes,
blocks (kind-specific rules for tables, images, findings and lists), sections,
templates, covers, documents (including theme/template references and metadata
keys), export formats, storage snapshots and cross-checks between a theme,
template and document. Stable codes include `invalid_type`, `invalid_value`,
`invalid_id`, `invalid_color`, `missing_field`, `unknown_field`,
`duplicate_id`, `out_of_range`, `missing_section`, `unknown_theme`,
`unknown_template` and `invalid_checksum`.

### `layout.py`

The deterministic layout engine.

- `wrap_text` performs greedy word wrapping with explicit newlines and
  hard-splitting of over-long words; `hard_wrap` splits at exact character
  boundaries; `chars_per_line` estimates glyphs from width and font size.
- `measure_block(block, theme, layout)` returns a `BlockMeasure` in **body
  line units** (one unit = one body line): headings scale by their own leading,
  code counts wrapped source lines plus padding, tables count wrapped rows,
  image placeholders derive height from the aspect ratio (3–24 lines), and
  findings/lists/quotes count wrapped entries. Headings are unsplittable and
  keep with the next block; paragraphs, code, tables, findings, quotes and
  lists are splittable; page breaks measure zero.
- `split_plan(lines, first_available, capacity, widow, orphan)` decides how a
  splittable block divides across pages, returning an empty plan when the
  first page cannot host at least the orphan minimum.
- `flow_pages` flows entries into fixed-capacity pages, honouring explicit
  breaks, section breaks, appendix starts, keep-with-next headings and the
  widow/orphan policy. Oversized unsplittable blocks are truncated to one page
  and recorded as `OverflowNotice` values.
- `paginate(composition)` assembles cover pages (unnumbered), TOC pages and
  content/appendix pages. TOC page numbers are physical (1-based across all
  pages) and converge in at most eight fixed-point iterations.
  `pagination_checksum` hashes the canonical pagination.

### `render.py`

- `escape_markdown` escapes Markdown control punctuation; `escape_html` uses
  `html.escape(quote=True)`; `code_fence` sizes a fence past any backtick run.
- `render_block_markdown`, `render_block_html` and `render_block_text` are the
  per-block renderers. Images become labelled placeholders (never `<img>`),
  findings become severity-tagged tables and page breaks become separators.
- `theme_css(theme, layout)` builds the embedded stylesheet exclusively from
  validated tokens; user text never reaches CSS.
- `compose_markdown(document, pagination)` renders the flowing document with
  page markers and a TOC; `compose_html(document, composition, pagination)`
  renders a self-contained page-per-page HTML export with running
  header/footer and continuation markers for split blocks; `compose_text`
  slices each block's rendered lines across its page fragments so the plain
  text preview follows the pagination.
- `render_report` returns a `RenderedReport`; `rendered_checksum` hashes the
  three bodies.

### `storage.py`

`RecordEntry` is an immutable revision (`kind`, `id`, `revision`, `sequence`,
`checksum`, `payload`). `ReportStore` keeps the live set plus append-only
history and offers `put`, `get`, `require`, `remove`, `ids`, `entries`,
`revisions`, `history`, `snapshot`, `restore`, `integrity_check`, `stats` and
`clear`. Snapshots are canonical JSON with version `1`; restoring validates the
snapshot shape and re-verifies every checksum (`StoreIntegrityError`).

### `service.py`

`ReportStudioService` owns the theme registry, the template registry (seeded
with `blank-report`, `pentest-standard` and `ctf-writeup`) and the document
store.

- Documents: `create_document` (template defaults merged with supplied
  sections), `create_from_template` behaviour via `template_id`, `document`,
  `documents`, `update_document`, `add_section`, `remove_section`,
  `clone_document`, `delete_document`.
- Rendering: `compose`, `paginate`, `render`, `export`, `page`, `outline`
  and `outline_tree`.
- Health: `validate_all`, `stats`, `health_report`, `snapshot`, `restore`
  and `audit_log` (bounded chronological view of an append-only sequence).

### `api.py`

`ReportApi` is a stateless router with a monotonic request id
(`req-000001`), a `describe()` manifest and an `ApiReply(status, body)`
envelope (`ApiMeta`, `ApiEnvelope[T]`, `ApiError`). Error replies carry the
backend's stable code, message and structured issues; ETags are weak tags over
the canonical payload.

| Route | Purpose |
| --- | --- |
| `report.health`, `report.stats` | Counters and store integrity |
| `report.theme.list/get/register` | Theme registry |
| `report.template.list/get/register/remove/validate` | Template registry |
| `report.document.create/get/list/update/delete/clone` | Document lifecycle |
| `report.document.section.add/remove` | Section editing |
| `report.document.outline/paginate/page` | Outline and pagination |
| `report.document.render/export` | All formats or one format |
| `report.validate/snapshot/restore` | Validation and portability |

## Invariants

1. Pagination pages are numbered contiguously from 1 and no page exceeds its
   capacity.
2. A section's TOC page equals the page of its synthetic section heading.
3. Every TOC page number refers to an existing page.
4. Splitting a block never leaves fewer lines than the widow policy at the top
   of the next page or the orphan policy at the bottom of the current page,
   unless the block itself is shorter than the policy.
5. HTML output contains no `<img>`, no external URL and no unescaped user text.
6. A store snapshot round-trips to the same canonical JSON, and any payload
   change is detected by checksum verification.
7. `src/redscribe/v6/__init__.py` stays byte-identical; the package exports
   nothing through it.

## Usage

```python
from redscribe.v6.report_studio.api import create_api
from redscribe.v6.report_studio.service import create_service
from redscribe.v6.report_studio.types import ParagraphBlock, Section

service = create_service()
document = service.create_document(
    "Quarterly engagement",
    template_id="pentest-standard",
    author="Ada Lovelace",
    organization="RedScribe",
    classification="Internal",
    date_label="2026-12-17",
)
service.add_section(
    document.id,
    Section(
        "details",
        "Detailed findings",
        (ParagraphBlock("p-1", "The OTP endpoint accepts unlimited guesses."),),
    ),
)
pagination = service.paginate(document.id)
html = service.export(document.id, "html")
api = create_api(service)
reply = api.handle("report.document.outline", {"id": document.id})
```

## Testing

`tests/v6_report_studio/` covers types, validation, layout, rendering,
storage, service and API:

```sh
PYTHONPATH=src python3 -m pytest -q -p no:asyncio --import-mode=importlib \
  tests/v6_report_studio/
```

The layout suite pins wrapping, measurement, split planning, widow/orphan
behaviour, overflow detection and TOC offsets; the render suite pins escaping
and the absence of external assets; the API suite pins envelopes, ETags,
request ids, pagination and error statuses.
