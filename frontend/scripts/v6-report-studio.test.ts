import assert from "node:assert/strict";
import test from "node:test";

import {
  API_VERSION,
  DEFAULT_LAYOUT,
  EXPORT_FORMATS,
  PAGE_PRESETS,
  blockLabel,
  blockTextLength,
  canonicalJson,
  clampZoom,
  coverPage,
  createEmptyDocument,
  documentBlockCount,
  documentSectionIds,
  findSection,
  formatIssue,
  highestSeverity,
  isApiEnvelope,
  isApiFailure,
  isExportFormat,
  issuesAt,
  makeCoverPage,
  makeLayout,
  makeMargins,
  makeSection,
  moveSection,
  pageHeight,
  pageWidth,
  parseExportFormat,
  parseFindingSeverity,
  removeSection,
  replaceSection,
  sectionBlockCount,
  severityRank,
  stableChecksum,
  truncateText,
  validationIssue,
  type FindingSummary,
  type ReportBlock,
  type ReportDocument,
  type Section,
} from "../src/features/v6-report-studio/types";
import {
  PRINT_THEMES,
  THEME_IDS,
  contrastLevel,
  contrastPair,
  contrastRatio,
  defaultTheme,
  hexToRgb,
  isPrintSafe,
  paletteContrastPairs,
  relativeLuminance,
  themeById,
  themeContrastGrade,
  themeContrastPairs,
  themeCssVariables,
  themeSwatches,
} from "../src/features/v6-report-studio/theme";
import {
  bodyWidthChars,
  charsPerLine,
  hardWrap,
  measureBlock,
  pageCapacity,
  totalMeasuredLines,
  wrapText,
} from "../src/features/v6-report-studio/measure";
import {
  buildFlow,
  composeDocument,
  flowPages,
  paginateDocument,
  paginationChecksum,
  splitPlan,
  tocEntriesFor,
  tocLineCount,
  tocPageCount,
} from "../src/features/v6-report-studio/paginate";
import {
  buildOutline,
  collectSectionIds,
  expandAll,
  flattenOutline,
  outlineStats,
  siblingIds,
  visibleOutlineIds,
} from "../src/features/v6-report-studio/outline";
import {
  codeFence,
  escapeHtml,
  escapeMarkdown,
  renderBlockHtml,
  renderBlockMarkdown,
  renderBlockText,
  renderExport,
  renderHtml,
  renderMarkdown,
  renderText,
  slugify,
  wrapPlain,
} from "../src/features/v6-report-studio/render";
import {
  MAX_HISTORY,
  canRedo,
  canUndo,
  initialStudioState,
  selectedSection,
  studioReducer,
  type StudioAction,
  type StudioState,
} from "../src/features/v6-report-studio/state";
import {
  REPORT_ROUTES,
  ReportApiError,
  ReportClient,
  decodeDocumentSummary,
  decodeExportResponse,
  decodeIssues,
  decodeMeta,
  decodeOutlineEntry,
  decodePageResponse,
  decodePagination,
  decodeRenderResponse,
  makeReply,
  type ApiReply,
  type ReportRequest,
} from "../src/features/v6-report-studio/api";

const THEME = PRINT_THEMES[0];

function paragraph(id: string, text: string): ReportBlock {
  return { blockId: id, kind: "paragraph", text, align: "left" };
}

function heading(id: string, text: string, level = 2): ReportBlock {
  return { blockId: id, kind: "heading", text, level };
}

function section(
  id: string,
  title: string,
  blocks: ReportBlock[] = [],
): Section {
  return makeSection({ id, title, blocks });
}

function sampleDocument(): ReportDocument {
  const sections = [
    section("one", "First section", [
      heading("h1", "Authentication"),
      paragraph("p1", "Body text with <script>alert(1)</script> and *stars*."),
      {
        blockId: "c1",
        kind: "code",
        code: "print('hi')\n```nested```",
        language: "python",
        caption: "Demo",
      },
      {
        blockId: "t1",
        kind: "table",
        columns: ["Name", "Value"],
        rows: [["alpha|beta", "1"]],
        caption: "Grid",
      },
      {
        blockId: "i1",
        kind: "image",
        alt: "Architecture",
        caption: "Figure 1",
        mime: "image/png",
        widthPx: 640,
        heightPx: 480,
        sourceId: "",
      },
      {
        blockId: "f1",
        kind: "findings",
        title: "Findings",
        caption: "",
        findings: [
          {
            findingId: "F-1",
            title: "XSS",
            severity: "high",
            cvss: 8.2,
            status: "open",
            summary: "Escape output.",
          },
        ],
      },
      {
        blockId: "q1",
        kind: "quote",
        text: "Measure twice.",
        attribution: "Carpenter",
      },
      {
        blockId: "l1",
        kind: "list",
        items: ["First", "Second"],
        ordered: true,
      },
      { blockId: "d1", kind: "divider" },
    ]),
    section("two", "Second section", [paragraph("p2", "More body")]),
  ];
  return createEmptyDocument({
    id: "doc-1",
    title: "Security report",
    subtitle: "Q4 engagement",
    author: "Ada Lovelace",
    organization: "RedScribe",
    classification: "INTERNAL",
    dateLabel: "2026-12-17",
    sections,
    appendix: [
      section("extra", "Extra data", [paragraph("p3", "Appendix body")]),
    ],
  });
}

// ---------------------------------------------------------------------------
// types
// ---------------------------------------------------------------------------

test("page geometry follows orientation", () => {
  assert.equal(pageWidth(DEFAULT_LAYOUT), PAGE_PRESETS.a4.widthPt);
  assert.equal(pageHeight(DEFAULT_LAYOUT), PAGE_PRESETS.a4.heightPt);
  const landscape = makeLayout({ orientation: "landscape" });
  assert.equal(pageWidth(landscape), PAGE_PRESETS.a4.heightPt);
  assert.equal(pageHeight(landscape), PAGE_PRESETS.a4.widthPt);
  const letter = makeLayout({ size: "letter" });
  assert.equal(pageWidth(letter), PAGE_PRESETS.letter.widthPt);
});

test("margins are validated", () => {
  assert.deepEqual(makeMargins({ top: 10 }), {
    top: 10,
    right: 56,
    bottom: 56,
    left: 56,
  });
  assert.throws(() => makeMargins({ top: -1 }), /between 0 and 288/);
  assert.throws(() => makeMargins({ left: Number.NaN }), /between 0 and 288/);
});

test("document helpers navigate sections", () => {
  const document = sampleDocument();
  assert.equal(documentSectionIds(document).length, 3);
  assert.equal(findSection(document, "extra")?.title, "Extra data");
  assert.equal(findSection(document, "missing"), null);
  assert.ok(documentBlockCount(document) > 8);
  assert.equal(coverPage(document).title, "Security report");
  const explicit = createEmptyDocument({
    cover: makeCoverPage({ title: "Untitled report", author: "Grace" }),
  });
  assert.equal(coverPage(explicit).author, "Grace");
});

test("sections can be replaced, removed and moved", () => {
  const document = sampleDocument();
  const replaced = replaceSection(document, section("one", "Renamed"));
  assert.equal(replaced.sections[0].title, "Renamed");
  const added = replaceSection(document, section("three", "Third"));
  assert.equal(added.sections.length, document.sections.length + 1);
  const removed = removeSection(added, "three");
  assert.equal(removed.sections.length, document.sections.length);
  const moved = moveSection(document, "two", -1);
  assert.equal(moved.sections[0].id, "two");
  assert.equal(moveSection(document, "one", -1), document);
  assert.equal(moveSection(document, "missing", 1), document);
  assert.equal(
    sectionBlockCount(document.sections[0]),
    document.sections[0].blocks.length,
  );
});

test("severity helpers order findings", () => {
  assert.ok(severityRank("critical") > severityRank("high"));
  assert.equal(parseFindingSeverity(" HIGH "), "high");
  assert.throws(
    () => parseFindingSeverity("catastrophic"),
    /Unknown finding severity/,
  );
  const findings: FindingSummary[] = [
    {
      findingId: "F-1",
      title: "A",
      severity: "low",
      cvss: 2,
      status: "open",
      summary: "",
    },
    {
      findingId: "F-2",
      title: "B",
      severity: "critical",
      cvss: 9,
      status: "open",
      summary: "",
    },
  ];
  assert.equal(highestSeverity(findings), "critical");
  assert.equal(highestSeverity([]), "info");
});

test("canonical json and checksums are deterministic", () => {
  assert.equal(canonicalJson({ b: 1, a: [2] }), '{"a":[2],"b":1}');
  assert.equal(stableChecksum({ b: 1, a: 2 }), stableChecksum({ a: 2, b: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
});

test("misc helpers", () => {
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abc", 4), "abc");
  assert.equal(truncateText("abc", 0), "");
  assert.equal(clampZoom(9), 2);
  assert.equal(clampZoom(0), 0.5);
  assert.equal(clampZoom(1.234), 1.23);
  assert.equal(API_VERSION, "6.0");
  assert.equal(EXPORT_FORMATS.length, 3);
  assert.equal(isExportFormat("html"), true);
  assert.equal(isExportFormat("pdf"), false);
  assert.equal(parseExportFormat("MD"), "markdown");
  assert.throws(() => parseExportFormat("pdf"), /Unknown export format/);
});

test("block helpers summarize content", () => {
  const code: ReportBlock = {
    blockId: "c1",
    kind: "code",
    code: "x = 1",
    language: "python",
    caption: "Cap",
  };
  assert.equal(blockLabel(code), "Cap");
  assert.equal(blockLabel(heading("h1", "Title")), "Title");
  assert.equal(blockLabel({ blockId: "d1", kind: "divider" }), "Divider");
  assert.equal(blockTextLength(code), 5);
  assert.equal(blockTextLength(paragraph("p1", "hello")), 5);
  assert.equal(blockTextLength({ blockId: "d1", kind: "divider" }), 0);
});

test("section and issue validation", () => {
  assert.throws(() => makeSection({ id: "-bad" }), /Invalid section id/);
  assert.throws(() => makeSection({ id: "ok", level: 4 }), /level/);
  const issue = validationIssue("bad", "Broken", "a.b");
  assert.equal(formatIssue(issue), "a.b: bad (Broken)");
  assert.equal(formatIssue(validationIssue("bad", "Broken")), "bad: Broken");
  assert.deepEqual(issuesAt([issue, validationIssue("x", "y")], "a.b"), [
    issue,
  ]);
  assert.throws(() => validationIssue("", "x"), /cannot be blank/);
});

test("api envelope guards", () => {
  assert.equal(isApiEnvelope({ data: 1, meta: {} }), true);
  assert.equal(isApiEnvelope({ data: 1 }), false);
  assert.equal(isApiFailure({ error: { code: "x", message: "y" } }), true);
  assert.equal(isApiFailure({ error: { code: "x" } }), false);
});

// ---------------------------------------------------------------------------
// theme
// ---------------------------------------------------------------------------

test("contrast math matches WCAG reference values", () => {
  assert.deepEqual(hexToRgb("#ffffff"), [255, 255, 255]);
  assert.throws(() => hexToRgb("white"), /Invalid hex color/);
  assert.equal(relativeLuminance("#ffffff"), 1);
  assert.equal(relativeLuminance("#000000"), 0);
  assert.equal(Math.round(contrastRatio("#ffffff", "#000000")), 21);
  assert.equal(contrastRatio("#000000", "#000000"), 1);
  assert.equal(contrastLevel(7), "AAA");
  assert.equal(contrastLevel(4.6), "AA");
  assert.equal(contrastLevel(3.2, true), "AA Large");
  assert.equal(contrastLevel(2), "Fail");
});

test("theme presets are unique, registered and print safe", () => {
  assert.deepEqual(THEME_IDS, [
    "print-classic",
    "print-mono",
    "print-contrast",
  ]);
  assert.equal(new Set(THEME_IDS).size, THEME_IDS.length);
  assert.equal(themeById("print-classic"), PRINT_THEMES[0]);
  assert.throws(() => themeById("nope"), /Unknown theme/);
  assert.equal(defaultTheme().id, "print-classic");
  for (const theme of PRINT_THEMES) {
    assert.equal(isPrintSafe(theme), true, theme.id);
    assert.notEqual(themeContrastGrade(theme), "Fail");
    assert.ok(themeContrastPairs(theme).length >= 6);
    assert.ok(themeSwatches(theme).length >= 5);
    assert.ok(Object.keys(themeCssVariables(theme)).includes("--rs-color-ink"));
  }
});

test("palette contrast pairs report the worst ratio", () => {
  const pairs = paletteContrastPairs(THEME.palette);
  assert.ok(pairs.every((pair) => pair.ratio >= 1));
  const low = contrastPair("Low", "#777777", "#888888");
  assert.equal(low.pass, false);
  assert.equal(low.level, "Fail");
});

// ---------------------------------------------------------------------------
// measure
// ---------------------------------------------------------------------------

test("wrapping is deterministic and splits long words", () => {
  assert.deepEqual(wrapText("alpha beta gamma", 10), ["alpha beta", "gamma"]);
  assert.deepEqual(wrapText("abcdefghij", 4), ["abcd", "efgh", "ij"]);
  assert.deepEqual(wrapText("one\n\nthree", 20), ["one", "", "three"]);
  assert.deepEqual(wrapText("", 10), [""]);
  assert.deepEqual(hardWrap("abcdef", 2), ["ab", "cd", "ef"]);
  assert.deepEqual(hardWrap("", 2), [""]);
  assert.equal(charsPerLine(100, 10), 20);
  assert.equal(charsPerLine(10, 0), 1);
});

test("block measurement grows with content", () => {
  const short = measureBlock(paragraph("p1", "short"), THEME, DEFAULT_LAYOUT);
  const long = measureBlock(
    paragraph("p2", "word ".repeat(400)),
    THEME,
    DEFAULT_LAYOUT,
  );
  assert.ok(long.lines > short.lines);
  assert.equal(long.splittable, true);
  const headingMeasure = measureBlock(
    heading("h1", "Title", 1),
    THEME,
    DEFAULT_LAYOUT,
  );
  assert.equal(headingMeasure.keepWithNext, true);
  assert.equal(headingMeasure.splittable, false);
  const pageBreak = measureBlock(
    { blockId: "b1", kind: "page_break", label: "" },
    THEME,
    DEFAULT_LAYOUT,
  );
  assert.equal(pageBreak.lines, 0);
  assert.ok(pageCapacity(THEME, DEFAULT_LAYOUT) > 30);
  assert.ok(bodyWidthChars(THEME, DEFAULT_LAYOUT) > 50);
  assert.ok(totalMeasuredLines([short, long]) > long.lines);
});

test("every block kind has a measurement", () => {
  const blocks: ReportBlock[] = [
    heading("h", "H"),
    paragraph("p", "P"),
    { blockId: "c", kind: "code", code: "x", language: "text", caption: "" },
    { blockId: "t", kind: "table", columns: ["A"], rows: [["1"]], caption: "" },
    {
      blockId: "i",
      kind: "image",
      alt: "A",
      caption: "",
      mime: "image/png",
      widthPx: 0,
      heightPx: 0,
      sourceId: "",
    },
    { blockId: "f", kind: "findings", title: "F", findings: [], caption: "" },
    { blockId: "q", kind: "quote", text: "Q", attribution: "" },
    { blockId: "l", kind: "list", items: ["a"], ordered: false },
    { blockId: "b", kind: "page_break", label: "" },
    { blockId: "d", kind: "divider" },
  ];
  const measures = blocks.map((block) =>
    measureBlock(block, THEME, DEFAULT_LAYOUT),
  );
  assert.equal(measures.length, 10);
  assert.ok(measures.every((measure) => measure.lines >= 0));
});

// ---------------------------------------------------------------------------
// paginate
// ---------------------------------------------------------------------------

test("composeDocument tags appendix sections", () => {
  const document = sampleDocument();
  const sections = composeDocument(document);
  assert.equal(
    sections.length,
    document.sections.length + document.appendix.length,
  );
  assert.equal(sections[0].pageKind, "content");
  assert.equal(sections[sections.length - 1].pageKind, "appendix");
  assert.equal(sections[sections.length - 1].pageBreakBefore, true);
});

test("splitPlan honours widows and orphans", () => {
  assert.deepEqual(splitPlan(5, 10, 10, 2, 2), [5]);
  assert.deepEqual(splitPlan(25, 10, 10, 2, 2), [10, 10, 5]);
  assert.deepEqual(splitPlan(11, 10, 10, 3, 2), [8, 3]);
  assert.deepEqual(splitPlan(15, 1, 10, 2, 3), []);
  assert.deepEqual(splitPlan(6, 2, 3, 10, 10), []);
  assert.deepEqual(splitPlan(0, 10, 10, 2, 2), []);
});

test("flowPages breaks on explicit page breaks", () => {
  const document = createEmptyDocument({
    sections: [
      section("one", "One", [
        paragraph("p1", "Before"),
        { blockId: "b1", kind: "page_break", label: "" },
        paragraph("p2", "After"),
      ]),
    ],
  });
  const result = flowPages(
    buildFlow(composeDocument(document)),
    THEME,
    document,
  );
  assert.equal(result.pages.length, 2);
  assert.deepEqual(
    result.pages[0].blocks.map((block) => block.blockId),
    ["section-title-one", "p1"],
  );
  assert.deepEqual(
    result.pages[1].blocks.map((block) => block.blockId),
    ["p2"],
  );
});

test("long paragraphs split across pages", () => {
  const document = createEmptyDocument({
    sections: [section("one", "One", [paragraph("p1", "word ".repeat(3000))])],
  });
  const result = flowPages(
    buildFlow(composeDocument(document)),
    THEME,
    document,
  );
  assert.ok(result.pages.length > 1);
  const fragments = result.pages.flatMap((page) =>
    page.blocks.filter((block) => block.blockId === "p1"),
  );
  assert.equal(fragments.length, result.pages.length);
  assert.equal(fragments[0].part, 1);
  assert.ok(fragments[0].parts > 1);
  assert.equal(
    fragments[fragments.length - 1].part,
    fragments[fragments.length - 1].parts,
  );
  assert.ok(
    result.pages.every((page) => {
      const used = page.blocks.reduce((total, block) => total + block.lines, 0);
      return used <= page.capacity;
    }),
  );
});

test("unsplittable blocks overflow loudly on a tiny page", () => {
  const layout = makeLayout({
    margins: makeMargins({ top: 280, right: 280, bottom: 280, left: 280 }),
  });
  const document = createEmptyDocument({
    layout,
    sections: [
      section("one", "One", [
        {
          blockId: "i1",
          kind: "image",
          alt: "Huge",
          caption: "",
          mime: "image/png",
          widthPx: 10,
          heightPx: 10_000,
          sourceId: "",
        },
      ]),
    ],
  });
  const result = flowPages(
    buildFlow(composeDocument(document)),
    THEME,
    document,
  );
  assert.equal(result.overflow.length, 1);
  assert.equal(result.overflow[0].blockId, "i1");
});

test("paginateDocument assembles cover, toc and content", () => {
  const document = sampleDocument();
  const pagination = paginateDocument(document, THEME);
  assert.equal(pagination.pages[0].kind, "cover");
  assert.equal(pagination.pages[0].numbered, false);
  assert.equal(pagination.pages[1].kind, "toc");
  assert.equal(pagination.pages[2].kind, "content");
  assert.equal(
    pagination.toc.length,
    document.sections.length + document.appendix.length,
  );
  for (const entry of pagination.toc) {
    assert.equal(pagination.sectionPages[entry.sectionId], entry.page);
  }
  assert.equal(pagination.capacityLines, pageCapacity(THEME, DEFAULT_LAYOUT));
  assert.ok(pagination.totalLines > 0);
  assert.equal(pagination.themeId, THEME.id);
});

test("pagination is deterministic and checksum-stable", () => {
  const document = sampleDocument();
  const first = paginateDocument(document, THEME);
  const second = paginateDocument(document, THEME);
  assert.deepEqual(first, second);
  assert.equal(paginationChecksum(first), paginationChecksum(second));
  const other = paginateDocument(
    createEmptyDocument({ title: "Other" }),
    THEME,
  );
  assert.notEqual(paginationChecksum(first), paginationChecksum(other));
});

test("toc measurement counts entries and pages", () => {
  const document = sampleDocument();
  const pagination = paginateDocument(document, THEME);
  assert.ok(
    tocLineCount(pagination.toc, THEME, document) > pagination.toc.length,
  );
  assert.equal(tocPageCount([], THEME, document), 0);
  assert.equal(tocPageCount(pagination.toc, THEME, document), 1);
  const entries = tocEntriesFor(
    composeDocument(document),
    { one: 1, two: 2 },
    2,
  );
  assert.deepEqual(
    entries.map((entry) => entry.page),
    [3, 4],
  );
});

// ---------------------------------------------------------------------------
// outline
// ---------------------------------------------------------------------------

test("outline nests by heading level", () => {
  const document = createEmptyDocument({
    sections: [
      section("a", "A", []),
      section("b", "B", []),
      section("c", "C", []),
      section("d", "D", []),
    ],
  });
  const nested = createEmptyDocument({
    sections: [
      makeSection({ id: "a", title: "A", level: 1 }),
      makeSection({ id: "b", title: "B", level: 2 }),
      makeSection({ id: "c", title: "C", level: 2 }),
      makeSection({ id: "d", title: "D", level: 1 }),
    ],
  });
  const tree = buildOutline(nested);
  assert.equal(tree.length, 2);
  assert.equal(tree[0].children.length, 2);
  assert.equal(tree[1].sectionId, "d");
  assert.deepEqual(collectSectionIds(tree), ["a", "b", "c", "d"]);
  assert.equal(expandAll(tree).size, 4);
  assert.deepEqual(siblingIds(tree, "b"), ["b", "c"]);
  assert.deepEqual(visibleOutlineIds(nested, new Set()), ["a", "d"]);
  const flat = flattenOutline(tree, new Set(["a"]));
  assert.deepEqual(
    flat.map((entry) => entry.sectionId),
    ["a", "b", "c", "d"],
  );
  assert.equal(flat[1].depth, 1);
  const stats = outlineStats(document);
  assert.equal(stats.sections, 4);
  assert.equal(stats.deepestLevel, 1);
});

// ---------------------------------------------------------------------------
// render
// ---------------------------------------------------------------------------

test("escaping helpers cover markup and attributes", () => {
  assert.equal(escapeMarkdown("*bold*"), "\\*bold\\*");
  assert.equal(escapeMarkdown("plain"), "plain");
  assert.equal(escapeHtml("<script>"), "&lt;script&gt;");
  assert.equal(escapeHtml('a "b" & c'), "a &quot;b&quot; &amp; c");
  assert.equal(codeFence("plain"), "```");
  assert.equal(codeFence("```"), "````");
  assert.equal(slugify("Hello, World!"), "hello-world");
  assert.equal(slugify("  "), "section");
});

test("markdown block rendering escapes content", () => {
  assert.equal(renderBlockMarkdown(heading("h", "Title", 1)), "# Title");
  assert.equal(
    renderBlockMarkdown(paragraph("p", "a *b* [c]")),
    "a \\*b\\* \\[c\\]",
  );
  const code = renderBlockMarkdown({
    blockId: "c",
    kind: "code",
    code: "```\nx",
    language: "python",
    caption: "",
  });
  assert.ok(code.startsWith("````python"));
  const table = renderBlockMarkdown({
    blockId: "t",
    kind: "table",
    columns: ["A", "B"],
    rows: [["1|2", "3"]],
    caption: "Cap",
  });
  assert.ok(table.includes("| A | B |"));
  assert.ok(table.includes("1\\|2"));
  const image = renderBlockMarkdown({
    blockId: "i",
    kind: "image",
    alt: "Diagram",
    caption: "Cap",
    mime: "image/png",
    widthPx: 0,
    heightPx: 0,
    sourceId: "",
  });
  assert.ok(image.includes("**Image:** Diagram"));
  assert.ok(!image.includes("!["));
});

test("html block rendering escapes and stays asset-free", () => {
  const rendered = renderBlockHtml(paragraph("p", "<script>alert(1)</script>"));
  assert.ok(!rendered.includes("<script>"));
  assert.ok(rendered.includes("&lt;script&gt;"));
  const image = renderBlockHtml({
    blockId: "i",
    kind: "image",
    alt: "Alt <text>",
    caption: "",
    mime: "image/png",
    widthPx: 10,
    heightPx: 20,
    sourceId: "",
  });
  assert.ok(!image.includes("<img"));
  assert.ok(!image.includes("src="));
  assert.ok(image.includes('aria-label="Alt &lt;text&gt;"'));
  const findings = renderBlockHtml({
    blockId: "f",
    kind: "findings",
    title: "Findings",
    findings: [
      {
        findingId: "F-1",
        title: "XSS",
        severity: "critical",
        cvss: 9.8,
        status: "open",
        summary: "",
      },
    ],
    caption: "",
  });
  assert.ok(findings.includes("rs-severity--critical"));
  assert.ok(findings.includes("<strong>XSS</strong>"));
  const anchor = renderBlockHtml(heading("h", "Title", 1), "section-one");
  assert.ok(anchor.includes('id="section-one"'));
});

test("text block rendering aligns tables and quotes", () => {
  const table = renderBlockText(
    {
      blockId: "t",
      kind: "table",
      columns: ["A", "B"],
      rows: [["1", "22"]],
      caption: "",
    },
    40,
  );
  assert.ok(table[0].startsWith("A"));
  assert.ok(table[0].includes(" | "));
  assert.ok(/^[-\+]+$/.test(table[1]));
  assert.deepEqual(
    renderBlockText(
      { blockId: "q", kind: "quote", text: "Hi", attribution: "Me" },
      20,
    ),
    ["> Hi", "> -- Me"],
  );
  const headingLines = renderBlockText(heading("h", "Title", 1), 20);
  assert.equal(headingLines[0], "TITLE");
  assert.equal(headingLines[1], "=".repeat(5));
  const list = renderBlockText(
    { blockId: "l", kind: "list", items: ["one", "two"], ordered: true },
    20,
  );
  assert.ok(list[0].startsWith("1. one"));
  assert.ok(list[1].startsWith("2. two"));
});

test("plain wrapping splits over-long lines", () => {
  const lines = wrapPlain("abcdefghij", 4);
  assert.deepEqual(lines, ["abcd", "efgh", "ij"]);
});

test("document exports are complete and escaped", () => {
  const document = sampleDocument();
  const pagination = paginateDocument(document, THEME);
  const markdown = renderMarkdown(document, pagination);
  assert.ok(markdown.startsWith("# Security report"));
  assert.ok(markdown.includes("## Contents"));
  assert.ok(markdown.includes("<!-- page "));
  assert.ok(markdown.includes("\\<script\\>"));

  const html = renderHtml(document, THEME, pagination);
  assert.ok(html.startsWith("<!DOCTYPE html>"));
  assert.ok(html.includes("<style>"));
  assert.ok(html.includes("</style>"));
  assert.ok(html.includes('class="rs-cover"'));
  assert.ok(html.includes('class="rs-toc"'));
  assert.ok(html.includes('href="#section-one"'));
  assert.ok(!html.includes("<script>"));
  assert.ok(!html.includes("src="));

  const text = renderText(document, THEME, pagination);
  assert.ok(text.includes("SECURITY REPORT"));
  assert.ok(text.includes("CONTENTS"));
  assert.ok(text.includes("-- page "));

  assert.equal(renderExport(document, THEME, "markdown", pagination), markdown);
  assert.equal(renderExport(document, THEME, "html", pagination), html);
  assert.equal(renderExport(document, THEME, "text", pagination), text);
});

// ---------------------------------------------------------------------------
// state
// ---------------------------------------------------------------------------

function run(state: StudioState, actions: StudioAction[]): StudioState {
  return actions.reduce(studioReducer, state);
}

test("initial state derives from the document", () => {
  const document = sampleDocument();
  const state = initialStudioState(document);
  assert.equal(state.themeId, document.themeId);
  assert.equal(state.layout, document.layout);
  assert.equal(state.zoom, 1);
  assert.equal(state.activePage, 1);
  assert.equal(state.exportFormat, "markdown");
  assert.equal(canUndo(state), false);
  assert.equal(canRedo(state), false);
});

test("zoom and page navigation clamp", () => {
  const state = initialStudioState();
  const zoomed = run(state, [{ type: "zoom/in" }, { type: "zoom/in" }]);
  assert.equal(zoomed.zoom, 1.2);
  assert.equal(
    run(zoomed, [
      { type: "zoom/out" },
      { type: "zoom/out" },
      { type: "zoom/out" },
    ]).zoom,
    0.9,
  );
  assert.equal(run(state, [{ type: "zoom/set", zoom: 99 }]).zoom, 2);
  assert.equal(run(state, [{ type: "zoom/reset" }]).zoom, 1);
  assert.equal(run(state, [{ type: "page/previous" }]).activePage, 1);
  assert.equal(
    run(state, [{ type: "page/next" }, { type: "page/next" }]).activePage,
    3,
  );
  assert.equal(run(state, [{ type: "page/set", page: 0 }]).activePage, 1);
});

test("document mutations are undoable and redoable", () => {
  const document = sampleDocument();
  const state = initialStudioState(document);
  const renamed = run(state, [
    { type: "document/patch", patch: { title: "Renamed" } },
  ]);
  assert.equal(renamed.document.title, "Renamed");
  assert.equal(canUndo(renamed), true);
  const undone = studioReducer(renamed, { type: "history/undo" });
  assert.equal(undone.document.title, document.title);
  assert.equal(canRedo(undone), true);
  const redone = studioReducer(undone, { type: "history/redo" });
  assert.equal(redone.document.title, "Renamed");
  const cleared = studioReducer(redone, {
    type: "document/patch",
    patch: { subtitle: "New" },
  });
  assert.equal(cleared.future.length, 0);
});

test("history is bounded", () => {
  let state = initialStudioState();
  for (let index = 0; index < MAX_HISTORY + 10; index += 1) {
    state = studioReducer(state, {
      type: "document/patch",
      patch: { subtitle: `S${index}` },
    });
  }
  assert.equal(state.past.length, MAX_HISTORY);
  const cleared = studioReducer(state, { type: "history/clear" });
  assert.equal(cleared.past.length, 0);
});

test("theme and layout actions record history", () => {
  const state = initialStudioState();
  const themed = studioReducer(state, {
    type: "theme/set",
    themeId: "print-mono",
  });
  assert.equal(themed.themeId, "print-mono");
  assert.equal(themed.document.themeId, "print-mono");
  const laidOut = studioReducer(themed, {
    type: "layout/patch",
    patch: { size: "letter" },
  });
  assert.equal(laidOut.layout.size, "letter");
  assert.equal(laidOut.past.length, 2);
});

test("selection, expansion and export actions", () => {
  const document = sampleDocument();
  let state = initialStudioState(document);
  state = studioReducer(state, { type: "section/select", sectionId: "one" });
  assert.equal(selectedSection(state)?.id, "one");
  assert.equal(
    selectedSection(
      studioReducer(state, { type: "section/select", sectionId: null }),
    ),
    null,
  );
  state = studioReducer(state, { type: "section/toggle", sectionId: "one" });
  assert.deepEqual(state.expanded, ["one"]);
  state = studioReducer(state, { type: "section/toggle", sectionId: "one" });
  assert.deepEqual(state.expanded, []);
  state = studioReducer(state, { type: "section/expandAll" });
  assert.ok(state.expanded.length >= 2);
  state = studioReducer(state, { type: "export/format", format: "html" });
  assert.equal(state.exportFormat, "html");
  state = studioReducer(state, { type: "export/body", body: "hello" });
  assert.equal(state.exportBody, "hello");
  const capped = studioReducer(state, {
    type: "export/body",
    body: "x".repeat(600_000),
  });
  assert.equal(capped.exportBody.length, 500_000);
  const status = studioReducer(state, { type: "status/set", status: "Done" });
  assert.equal(status.status, "Done");
});

test("section move is undoable; reset starts over", () => {
  const document = sampleDocument();
  let state = initialStudioState(document);
  state = studioReducer(state, {
    type: "section/move",
    sectionId: "two",
    delta: -1,
  });
  assert.equal(state.document.sections[0].id, "two");
  state = studioReducer(state, { type: "history/undo" });
  assert.equal(state.document.sections[0].id, "one");
  const reset = studioReducer(state, {
    type: "state/reset",
    document: createEmptyDocument({ title: "Fresh" }),
    themeId: "print-mono",
  });
  assert.equal(reset.document.title, "Fresh");
  assert.equal(reset.themeId, "print-mono");
  assert.equal(reset.past.length, 0);
});

// ---------------------------------------------------------------------------
// api
// ---------------------------------------------------------------------------

test("api decoders tolerate partial payloads", () => {
  assert.deepEqual(
    decodeIssues({
      issues: [{ code: "bad", message: "x", path: "p" }, "nope"],
    }),
    [{ code: "bad", message: "x", path: "p" }],
  );
  assert.deepEqual(decodeIssues({}), []);
  const meta = decodeMeta({ request_id: "req-1", page: 2, total: 5 });
  assert.equal(meta.requestId, "req-1");
  assert.equal(meta.page, 2);
  assert.equal(meta.total, 5);
  assert.equal(decodeMeta(null).page, 1);
  const summary = decodeDocumentSummary({
    id: "doc-1",
    title: "Report",
    template_id: "blank-report",
    theme_id: "print-classic",
    section_count: 2,
    block_count: 7,
    revision: 3,
  });
  assert.deepEqual(summary, {
    id: "doc-1",
    title: "Report",
    templateId: "blank-report",
    themeId: "print-classic",
    sectionCount: 2,
    blockCount: 7,
    revision: 3,
  });
  const outline = decodeOutlineEntry({
    section_id: "s1",
    title: "One",
    page: 3,
  });
  assert.equal(outline.page, 3);
  assert.equal(outline.appendix, false);
  assert.equal(decodeOutlineEntry({}).page, null);
});

test("pagination decoding maps snake_case fields", () => {
  const pagination = decodePagination({
    theme_id: "print-classic",
    pages: [
      {
        number: 1,
        kind: "cover",
        blocks: [],
        capacity: 40,
        numbered: false,
      },
      {
        number: 2,
        kind: "content",
        blocks: [
          {
            block_id: "p1",
            kind: "paragraph",
            lines: 3,
            section_id: "s1",
            part: 1,
            parts: 2,
          },
        ],
        capacity: 40,
        numbered: true,
      },
    ],
    toc: [
      { section_id: "s1", title: "One", page: 2, level: 1, appendix: false },
    ],
    section_pages: { s1: 2 },
    capacity_lines: 40,
    total_lines: 3,
    overflow: [{ block_id: "b1", reason: "too tall", lines: 50, capacity: 40 }],
  });
  assert.equal(pagination.themeId, "print-classic");
  assert.equal(pagination.pages.length, 2);
  assert.equal(pagination.pages[0].numbered, false);
  assert.equal(pagination.pages[1].blocks[0].blockId, "p1");
  assert.equal(pagination.pages[1].blocks[0].sectionId, "s1");
  assert.equal(pagination.toc[0].page, 2);
  assert.equal(pagination.sectionPages.s1, 2);
  assert.equal(pagination.overflow[0].capacity, 40);
  assert.equal(pagination.capacityLines, 40);
});

test("response decoders map optional bodies", () => {
  const page = decodePageResponse({
    page: { number: 3, kind: "appendix", blocks: [], capacity: 10 },
    total_pages: 9,
  });
  assert.equal(page.page.kind, "appendix");
  assert.equal(page.totalPages, 9);
  const render = decodeRenderResponse({
    document_id: "doc-1",
    line_counts: { markdown: 3, html: 10 },
    markdown: "# T",
  });
  assert.equal(render.documentId, "doc-1");
  assert.equal(render.lineCounts.html, 10);
  assert.equal(render.html, undefined);
  const exported = decodeExportResponse({
    document_id: "doc-1",
    format: "text",
    body: "hi",
  });
  assert.deepEqual(exported, {
    documentId: "doc-1",
    format: "text",
    body: "hi",
  });
});

function fakeTransport(handler: (request: ReportRequest) => ApiReply): {
  transport: (request: ReportRequest) => ApiReply;
  calls: ReportRequest[];
} {
  const calls: ReportRequest[] = [];
  return {
    calls,
    transport: (request) => {
      calls.push(request);
      return handler(request);
    },
  };
}

function envelope(data: unknown, meta: Record<string, unknown> = {}): ApiReply {
  return makeReply(200, {
    data,
    meta: { request_id: "req-1", version: "6.0", ...meta },
  });
}

test("client decodes success envelopes and records requests", async () => {
  const fake = fakeTransport(() => envelope({ status: "ok" }));
  const client = new ReportClient(fake.transport);
  const reply = await client.health();
  assert.equal(reply.data.status, "ok");
  assert.equal(reply.meta.requestId, "req-1");
  assert.equal(fake.calls[0].route, REPORT_ROUTES.health);
});

test("client raises structured errors", async () => {
  const fake = fakeTransport(() =>
    makeReply(422, {
      error: {
        code: "invalid_document",
        message: "Cover title must match",
        details: {
          issues: [
            { code: "invalid_value", message: "mismatch", path: "cover.title" },
          ],
        },
      },
    }),
  );
  const client = new ReportClient(fake.transport);
  await assert.rejects(
    () => client.getDocument("doc-1"),
    (error: unknown) => {
      assert.ok(error instanceof ReportApiError);
      assert.equal(error.status, 422);
      assert.equal(error.code, "invalid_document");
      assert.equal(error.issues[0].path, "cover.title");
      assert.equal(error.asBody().code, "invalid_document");
      return true;
    },
  );
});

test("client routes and decodes each document operation", async () => {
  const fake = fakeTransport((request) => {
    if (request.route === REPORT_ROUTES.documentList) {
      return envelope(
        [
          {
            id: "doc-1",
            title: "One",
            template_id: "blank-report",
            theme_id: "print-classic",
          },
        ],
        { total: 1 },
      );
    }
    if (request.route === REPORT_ROUTES.paginate) {
      return envelope({
        theme_id: "print-classic",
        pages: [],
        toc: [],
        section_pages: {},
        capacity_lines: 40,
      });
    }
    if (request.route === REPORT_ROUTES.export) {
      return envelope({
        document_id: "doc-1",
        format: "markdown",
        body: "# T",
      });
    }
    if (request.route === REPORT_ROUTES.restore) {
      return envelope({ restored: true });
    }
    return envelope({ id: "doc-1" });
  });
  const client = new ReportClient(fake.transport);
  const documents = await client.listDocuments(2, 10);
  assert.equal(documents.data[0].title, "One");
  assert.equal(documents.meta.total, 1);
  assert.deepEqual(fake.calls[0].payload, { page: 2, per_page: 10 });
  const pagination = await client.paginate("doc-1");
  assert.equal(pagination.data.capacityLines, 40);
  const exported = await client.exportDocument("doc-1", "markdown");
  assert.equal(exported.data.body, "# T");
  assert.deepEqual(fake.calls[2].payload, { id: "doc-1", format: "markdown" });
  const restored = await client.restore({ version: 1 });
  assert.equal(restored.data.restored, true);
  await client.addSection("doc-1", { id: "s1", title: "One" }, true);
  assert.equal(fake.calls[4].payload.appendix, true);
  await client.removeSection("doc-1", "s1");
  assert.deepEqual(fake.calls[5].payload, { id: "doc-1", section_id: "s1" });
  await client.updateDocument("doc-1", { title: "Two" });
  assert.deepEqual(fake.calls[6].payload, {
    id: "doc-1",
    patch: { title: "Two" },
  });
  await client.render("doc-1", true);
  assert.deepEqual(fake.calls[7].payload, {
    id: "doc-1",
    include_bodies: true,
  });
});
