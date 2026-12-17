# RedScribe v6 — Report studio (frontend)

This document describes the TypeScript/React half of the
`dev/v6-08-report-studio` branch. It owns
`frontend/src/features/v6-report-studio/`, the node:test suite
`frontend/scripts/v6-report-studio.test.ts` and the manifest
`frontend/scripts/test-suites/v6-08.json`.

## Design rules

- Only dependencies already declared by the frontend are used: `react`,
  `react-dom` and `zustand` (the feature itself needs only React and Zustand).
- Domain logic lives in pure modules with no React imports so node:test can
  exercise it without a DOM or a transport.
- The browser pagination engine follows the same measurement and policy rules
  as `src/redscribe/v6/report_studio/layout.py`, so the preview matches the
  backend export.
- No clock, randomness, network access or external assets. Exports are
  self-contained strings.
- Components are accessible: labelled controls, a WAI-ARIA tree with roving
  tab stop, a native radio group for themes, `aria-live` status regions,
  keyboard page navigation, visible focus outlines, reduced-motion support and
  print styles.

## Module map

### `types.ts`

The shared vocabulary and pure helpers:

- Page geometry: `PAGE_PRESETS` (A4, Letter in points), `PageSize`,
  `Orientation`, `Margins`, `PageLayout`, `DEFAULT_LAYOUT`, `pageWidth`,
  `pageHeight`, `contentWidth`, `contentHeight`, `makeMargins`, `makeLayout`,
  `layoutRotated`.
- Design tokens: `TypeStyle`, `TypographyScale`, `ColorPalette`,
  `SpacingScale`, `Theme`, `makeTypeStyle`, `makeTypography`, `makePalette`,
  `makeSpacing`, `headingStyle`, `lineHeightPt`, `bodyLinePt`.
- Blocks: `BLOCK_KINDS`, the `*Block` interfaces, `ReportBlock` union,
  `FindingSummary`, `FindingSeverity` ordering, `blockLabel`,
  `blockTextLength`, `IMAGE_MIME_TYPES`.
- Documents: `Section`, `TemplateSection`, `CoverPage`, `ReportTemplate`,
  `ReportDocument`, `createEmptyDocument`, `makeSection`, `makeCoverPage`,
  `coverPage`, `findSection`, `replaceSection`, `removeSection`,
  `moveSection`, `documentBlockCount`, `documentSectionIds`.
- Pagination: `PageKind`, `PlacedBlock`, `ReportPage`, `TocEntry`,
  `OverflowNotice`, `Pagination`, `ComposedSection`, `pageUsedLines`,
  `pageFillRatio`, `pageByNumber`, `pagesOfKind`, `sectionPage`.
- Validation and API: `ValidationIssue`, `validationIssue`, `formatIssue`,
  `issuesAt`, `firstIssue`, `ApiMeta`, `ApiEnvelope`, `ApiErrorBody`,
  `ApiFailure`, `isApiEnvelope`, `isApiFailure`, `apiMetaFromWire`,
  `apiMetaToWire`.
- Exports: `EXPORT_FORMATS`, `EXPORT_LABELS`, `parseExportFormat`.
- Generic helpers: `canonicalJson`, `stableChecksum`, `clamp`, `clampZoom`,
  `truncateText`, `uniqueStrings`, `formatPageNumber`.

### `theme.ts`

Three print presets (`print-classic`, `print-mono`, `print-contrast`) plus
WCAG contrast analysis: `hexToRgb`, `relativeLuminance`, `contrastRatio`,
`contrastLevel`, `contrastPair`, `paletteContrastPairs`, `themeContrastPairs`,
`isPrintSafe`, `themeContrastGrade`, `themeCssVariables`, `themeSwatches`,
`themeById`, `defaultTheme`.

### `measure.ts`

`wrapText`, `hardWrap`, `charsPerLine`, `bodyWidthChars`, `pageCapacity`,
`measureBlock` and `totalMeasuredLines`. Heights are body line units, exactly
as in the Python engine.

### `paginate.ts`

`composeDocument` (sections plus appendix with a forced first appendix
break), `buildFlow` (synthetic section headings), `splitPlan`, `flowPages`
(page breaks, section breaks, keep-with-next, widow/orphan, overflow) and
`paginateDocument` (cover, TOC and content assembly with physical page
numbers), plus `tocLineCount`, `tocPageCount`, `tocEntriesFor`,
`paginationChecksum` and `documentPolicy`.

### `outline.ts`

`buildOutline` nests sections by heading level, `flattenOutline` projects the
tree through expansion state, and `collectSectionIds`, `expandAll`,
`siblingIds`, `outlineStats` and `visibleOutlineIds` support the tree UI.

### `render.ts`

Escaping (`escapeMarkdown`, `escapeHtml`, `codeFence`), block renderers
(`renderBlockMarkdown`, `renderBlockHtml`, `renderBlockText`), document
exporters (`renderMarkdown`, `renderHtml`, `renderText`, `renderExport`) and
`themeStylesheet`. HTML output never contains `<img>`, external URLs or
unescaped user text.

### `state.ts`

A pure reducer (`studioReducer`) over `StudioState`:

- design snapshot: `document`, `themeId`, `layout`
- view state: `selectedSectionId`, `expanded`, `zoom`, `activePage`,
  `exportFormat`, `exportBody`, `status`
- bounded undo/redo stacks (`past`, `future`, `MAX_HISTORY = 50`)

Actions cover document set/patch, section select/toggle/expand/move, theme and
layout changes, zoom, page navigation, export format/body, status and history
undo/redo/clear/reset. `useReportStudioStore` is the Zustand hook; selectors
`selectedSection`, `canUndo` and `canRedo` are exported for tests.

### `api.ts`

`REPORT_ROUTES` mirrors the backend route names. `ReportClient` takes a
`ReportTransport` (`(request) => ApiReply | Promise<ApiReply>`) and exposes one
typed method per route: `health`, `stats`, theme and template registry calls,
document CRUD/clone, section add/remove, `outline`, `paginate`, `page`,
`render`, `exportDocument`, `validate`, `snapshot` and `restore`. Error
replies raise `ReportApiError` with the stable code, details and decoded
issues. Decoders (`decodePagination`, `decodePageResponse`,
`decodeRenderResponse`, `decodeExportResponse`, `decodeDocumentSummary`,
`decodeOutlineEntry`, `decodeIssues`, `decodeMeta`) map snake_case wire
payloads onto the camelCase models.

### Components

- `ReportStudio.tsx` composes the surface: toolbar (title field, status,
  undo/redo, optional backend check), outline panel, canvas, inspector and
  export bar. It syncs a supplied document into the store by
  `id:revision`, derives pagination and outline with `useMemo`, and handles
  Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z globally.
- `OutlineTree.tsx` implements the ARIA tree pattern (roving tab stop, arrow
  keys, Home/End, expand/collapse, move up/down).
- `PageCanvas.tsx` is the paginated print preview: zoom buttons, slider and
  keyboard shortcuts, a page rail, page-sheet projection with running
  header/footer, cover and TOC rendering and continuation markers.
- `ThemePicker.tsx` is a native radio group with palette swatches, contrast
  grade badges and per-pair contrast rows for the selected theme.
- `PageDesigner.tsx` edits paper, orientation, margins, furniture and
  widow/orphan policy with local validation and an `role="alert"` error list.
- `ExportBar.tsx` provides format tabs (`role="tablist"`), render and copy
  actions and a read-only preview panel.

### `report-studio.css`

Scoped under `.rs-studio`: a three-column workspace, dark control chrome,
paper-styled preview sheets, tree/theme/form states, `:focus-visible`
outlines, responsive breakpoints, reduced-motion handling and a print
stylesheet that hides the chrome and prints the pages.

## State flow

1. A document enters the store with `document/set` (undoable).
2. Design edits (`document/patch`, `section/move`, `theme/set`,
   `layout/patch`) push a snapshot onto `past` and clear `future`.
3. Pagination is derived, never stored: `paginateDocument(document, theme)`.
4. Export bodies are derived on demand and kept in `exportBody` for preview.
5. `history/undo` and `history/redo` swap snapshots; view state is preserved.

## Accessibility

- The outline is a `role="tree"` with `aria-level`, `aria-selected`,
  `aria-expanded` and one tab stop.
- Themes use native radio inputs inside a labelled `radiogroup`.
- Page navigation is keyboard operable from the preview region and announced
  through `aria-live` counters.
- Status messages use `role="status"`; validation failures use
  `role="alert"`.
- Every interactive control has an accessible name and a focus-visible style.

## Testing

```sh
cd frontend
npm run typecheck
npm test
```

`v6-report-studio.test.ts` contains 44 node:test cases covering geometry,
margins, document helpers, severity ordering, canonical JSON, validation
helpers, envelope guards, WCAG contrast math, theme presets, wrapping and
measurement, split planning, page flow (breaks, splitting, overflow),
pagination determinism and TOC offsets, outline nesting, Markdown/HTML/text
escaping and asset-freedom, reducer transitions (zoom, pages, undo/redo,
bounded history, reset) and the API client with a fake transport.
