import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  DEFAULT_STOP_WORDS,
  analyzeTerms,
  analyzeTokens,
  prefixOf,
  splitIdentifier,
  stem,
  termFrequencies,
  termPositions,
  termSet,
  tokenize,
} from "../src/features/v6-search-index/analyzer";
import {
  appendFacetQuery,
  availableFacetValues,
  facetSelectionToQuery,
  facetShare,
  filterHits,
  groupFacets,
  isFacetSelected,
  pruneFacetSelection,
  selectedValues,
} from "../src/features/v6-search-index/facets";
import {
  highlightTerms,
  segmentsForTerms,
  snippetPlainText,
  snippetSegments,
  snippetTerms,
  spanAtOffset,
  spanCoverage,
} from "../src/features/v6-search-index/highlight";
import {
  draftIssuesToMessages,
  lexQuery,
  normalizeField,
  parseQueryDraft,
  querySummary,
  serializeClause,
  serializeClauses,
  withField,
  withNegated,
  withoutClause,
} from "../src/features/v6-search-index/query";
import {
  groupHits,
  hitKey,
  hitMatchesField,
  nextSelectedId,
  paginate,
  rankedHits,
  scoreShare,
  summarizeResult,
  topMatchedTerms,
} from "../src/features/v6-search-index/results";
import {
  checksumMatches,
  facetDistribution,
  postingsPerTerm,
  shortChecksum,
  statsFootnote,
  statsHealth,
  statsRows,
  tokensPerDocument,
  vocabularyRatio,
} from "../src/features/v6-search-index/stats";
import {
  applySearchAction,
  createSearchConsoleStore,
  initialSearchCore,
  selectActiveFacetCount,
  selectHasResults,
  selectPage,
  selectSelectedHit,
  selectVisibleHits,
  type SearchConsoleAction,
} from "../src/features/v6-search-index/state";
import {
  FacetKind,
  GroupBy,
  RankingMode,
  SearchStatus,
  canonicalJson,
  clampLimit,
  clampSnippetLength,
  documentChecksum,
  emptyFacetSelection,
  facetLabel,
  facetSelectionCount,
  facetSelectionIsEmpty,
  facetSelectionKey,
  formatBytes,
  formatCount,
  formatPercent,
  formatScore,
  isFacetKind,
  isRankingMode,
  mergeSpans,
  normalizeFacetSelection,
  parseFacetKind,
  parseRankingMode,
  rankingLabel,
  sortFacetValues,
  spanSegments,
  toggleFacetSelection,
  topFacetValues,
  truncatedId,
  type Facet,
  type FacetSelection,
  type SearchDocument,
  type SearchHit,
  type SearchResult,
} from "../src/features/v6-search-index/types";
import {
  SearchClient,
  SearchClientError,
  SearchRoute,
  apiMetaFromWire,
  apiMetaToWire,
  documentFromWire,
  documentInputToWire,
  facetFromWire,
  hitFromWire,
  parseEnvelope,
  parseFailure,
  queryOptionsToWire,
  rankingFromWire,
  rankingToWire,
  resultFromWire,
  snippetFromWire,
  statsFromWire,
  suggestionFromWire,
  validationIssueFromWire,
  type SnapshotPayload,
  type Transport,
} from "../src/features/v6-search-index/api";

function hit(overrides: Partial<SearchHit> = {}): SearchHit {
  return {
    docId: "n1",
    title: "SQL injection",
    score: 2,
    matchedTerms: ["sql"],
    tags: ["web"],
    fields: ["target"],
    snippet: {
      text: "SQL injection notes",
      spans: [{ start: 0, end: 3, term: "sql" }],
      truncatedStart: false,
      truncatedEnd: false,
    },
    breakdown: { bm25: 1.5, title: 0.5, tag: 0, field: 0, total: 2 },
    revision: 1,
    ...overrides,
  };
}

function result(overrides: Partial<SearchResult> = {}): SearchResult {
  return {
    query: "sql",
    hits: [hit()],
    total: 1,
    facets: [
      {
        name: "tags",
        kind: FacetKind.TAG,
        values: [
          { value: "web", count: 2 },
          { value: "sqli", count: 1 },
        ],
      },
      {
        name: "fields",
        kind: FacetKind.FIELD,
        values: [{ value: "target", count: 1 }],
      },
    ],
    suggestions: [],
    revision: 3,
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function envelope(
  data: unknown,
  meta: Record<string, unknown> = {},
): Record<string, unknown> {
  return {
    data,
    meta: {
      request_id: "req-000001",
      page: 1,
      per_page: 50,
      total: 0,
      etag: 'W/"abc"',
      version: "6.0",
      ...meta,
    },
  };
}

describe("types", () => {
  it("canonicalizes JSON with sorted keys", () => {
    assert.equal(
      canonicalJson({ b: 1, a: [2, { d: 3, c: 4 }] }),
      '{"a":[2,{"c":4,"d":3}],"b":1}',
    );
    assert.equal(canonicalJson(null), "null");
    assert.equal(canonicalJson("x"), '"x"');
  });

  it("clamps limits and snippet lengths", () => {
    assert.equal(clampLimit(0), 1);
    assert.equal(clampLimit(500), 100);
    assert.equal(clampLimit(Number.NaN), 20);
    assert.equal(clampLimit(7.9), 7);
    assert.equal(clampSnippetLength(2), 16);
    assert.equal(clampSnippetLength(999), 320);
    assert.equal(clampSnippetLength(80), 80);
  });

  it("formats numbers deterministically", () => {
    assert.equal(formatCount(1234567), "1,234,567");
    assert.equal(formatCount(-5), "-5");
    assert.equal(formatScore(1.2345), "1.23");
    assert.equal(formatScore(Number.NaN), "0.00");
    assert.equal(formatPercent(1, 4), "25%");
    assert.equal(formatPercent(1, 0), "0%");
    assert.equal(formatBytes(512), "512 B");
    assert.equal(formatBytes(1536), "1.5 KB");
    assert.equal(truncatedId("abcdefghijkl"), "abcdefghi…");
    assert.equal(truncatedId("short"), "short");
  });

  it("merges and clips highlight spans", () => {
    const spans = [
      { start: 6, end: 10, term: "b" },
      { start: 0, end: 3, term: "a" },
      { start: 2, end: 5, term: "c" },
    ];
    assert.deepEqual(mergeSpans(spans), [
      { start: 0, end: 5, term: "a" },
      { start: 6, end: 10, term: "b" },
    ]);
  });

  it("splits text into plain and highlighted segments", () => {
    const segments = spanSegments("hello world", [
      { start: 6, end: 11, term: "world" },
    ]);
    assert.deepEqual(
      segments.map((segment) => [segment.text, segment.highlighted]),
      [
        ["hello ", false],
        ["world", true],
      ],
    );
    const clipped = spanSegments("abc", [{ start: 1, end: 99, term: "x" }]);
    assert.deepEqual(
      clipped.map((segment) => [segment.text, segment.highlighted]),
      [
        ["a", false],
        ["bc", true],
      ],
    );
    assert.deepEqual(spanSegments("", []), []);
  });

  it("normalizes and toggles facet selections", () => {
    const selection = normalizeFacetSelection({
      tag: ["b", "a", "b", " "],
      field: ["z"],
    });
    assert.deepEqual(selection, { tag: ["a", "b"], field: ["z"] });
    const toggled = toggleFacetSelection(selection, FacetKind.TAG, "a");
    assert.deepEqual(toggled.tag, ["b"]);
    const added = toggleFacetSelection(toggled, FacetKind.FIELD, "y");
    assert.deepEqual(added.field, ["y", "z"]);
    assert.equal(facetSelectionCount(added), 3);
    assert.equal(facetSelectionIsEmpty(emptyFacetSelection()), true);
    assert.notEqual(facetSelectionKey(selection), facetSelectionKey(added));
  });

  it("sorts facet values by count then name", () => {
    const values = [
      { value: "b", count: 1 },
      { value: "a", count: 2 },
      { value: "c", count: 1 },
    ];
    assert.deepEqual(
      sortFacetValues(values).map((value) => value.value),
      ["a", "b", "c"],
    );
    assert.equal(topFacetValues(values, 1)[0]?.value, "a");
  });

  it("parses facet kinds and ranking modes", () => {
    assert.equal(isFacetKind("tag"), true);
    assert.equal(isFacetKind("nope"), false);
    assert.equal(parseFacetKind("field"), FacetKind.FIELD);
    assert.throws(() => parseFacetKind("nope"), /Unknown facet/);
    assert.equal(isRankingMode("bm25"), true);
    assert.equal(parseRankingMode("tfidf"), RankingMode.TFIDF);
    assert.throws(() => parseRankingMode("cosine"), /Unknown ranking/);
    assert.equal(rankingLabel(RankingMode.TFIDF), "TF-IDF");
    assert.equal(facetLabel(FacetKind.FIELD), "Fields");
  });

  it("checksums documents", () => {
    const document: SearchDocument = {
      id: "n1",
      title: "T",
      body: "B",
      tags: ["a"],
      fields: { k: "v" },
      revision: 1,
      sequence: 1,
    };
    assert.equal(documentChecksum(document), documentChecksum({ ...document }));
    assert.notEqual(
      documentChecksum(document),
      documentChecksum({ ...document, title: "Other" }),
    );
  });
});

describe("analyzer", () => {
  it("splits identifiers", () => {
    assert.deepEqual(splitIdentifier("snake_case"), ["snake", "case"]);
    assert.deepEqual(splitIdentifier("kebab-case"), ["kebab", "case"]);
    assert.deepEqual(splitIdentifier("XMLParser"), ["xml", "parser"]);
    assert.deepEqual(splitIdentifier("camelCase"), ["camel", "case"]);
  });

  it("tokenizes with offsets", () => {
    const pieces = tokenize("SQL snake_case XMLParser");
    assert.deepEqual(
      pieces.map((piece) => piece.text),
      ["sql", "snake", "case", "xml", "parser"],
    );
    for (const piece of pieces) {
      assert.equal(
        "SQL snake_case XMLParser".slice(piece.start, piece.end).toLowerCase(),
        piece.text,
      );
    }
  });

  it("analyzes tokens with positions and stop words", () => {
    const tokens = analyzeTokens("the quick brown fox");
    assert.deepEqual(
      tokens.map((token) => token.term),
      ["quick", "brown", "fox"],
    );
    assert.deepEqual(
      tokens.map((token) => token.position),
      [0, 1, 2],
    );
    assert.deepEqual(analyzeTerms("running tests"), ["run", "test"]);
    assert.deepEqual([...termSet("sql sql injection")], ["sql", "injection"]);
    assert.equal(DEFAULT_STOP_WORDS.has("the"), true);
  });

  it("honors analyzer options", () => {
    assert.deepEqual(analyzeTerms("running notes", { stem: false }), [
      "running",
      "notes",
    ]);
    assert.deepEqual(analyzeTerms("camelCase", { splitCamel: false }), [
      "camelcase",
    ]);
    assert.deepEqual(
      analyzeTerms("a ab abc abcd", { minLength: 3, maxLength: 3 }),
      ["abc"],
    );
    assert.deepEqual(analyzeTerms("the fox", { stopWords: new Set(["fox"]) }), [
      "the",
    ]);
  });

  it("stems plural and ing forms", () => {
    assert.equal(stem("queries"), "query");
    assert.equal(stem("hashes"), "hash");
    assert.equal(stem("boxes"), "box");
    assert.equal(stem("running"), "run");
    assert.equal(stem("testing"), "test");
    assert.equal(stem("status"), "status");
    assert.equal(stem("8080"), "8080");
  });

  it("returns prefixes and frequency maps", () => {
    assert.equal(prefixOf("SQL inject*"), "inject");
    assert.equal(prefixOf("snake_ca"), "ca");
    assert.deepEqual(
      [...termFrequencies(["a", "b", "a"])],
      [
        ["a", 2],
        ["b", 1],
      ],
    );
    assert.deepEqual(
      [...(termPositions(["a", "b", "a"]).get("a") ?? [])],
      [0, 2],
    );
  });
});

describe("query draft", () => {
  it("lexes operators, phrases and parentheses", () => {
    const lexemes = lexQuery(
      'title:"sql injection" AND (web OR NOT xss) && -nmap',
    );
    assert.deepEqual(
      lexemes.map((lexeme) => lexeme.kind),
      [
        "word",
        "phrase",
        "and",
        "lparen",
        "word",
        "or",
        "not",
        "word",
        "rparen",
        "and",
        "not",
        "word",
      ],
    );
    assert.equal(lexemes[0]?.text, "title:");
    assert.equal(lexemes[1]?.text, "sql injection");
  });

  it("handles unterminated phrases as a trailing phrase", () => {
    const lexemes = lexQuery('"open ended');
    assert.equal(lexemes.length, 1);
    assert.equal(lexemes[0]?.kind, "phrase");
  });

  it("parses clauses with fields, negation, phrases and prefixes", () => {
    const draft = parseQueryDraft(
      'title:sql -tag:web "prepared statements" sec*',
    );
    assert.deepEqual(
      draft.clauses.map((clause) => [
        clause.kind,
        clause.text,
        clause.field,
        clause.negated,
      ]),
      [
        ["term", "sql", "title", false],
        ["term", "web", "tags", true],
        ["phrase", "prepared statements", null, false],
        ["prefix", "sec", null, false],
      ],
    );
    assert.deepEqual(draft.issues, []);
  });

  it("drops stop-word clauses but keeps stop-word prefixes", () => {
    const draft = parseQueryDraft("the of the*");
    assert.equal(draft.clauses.length, 1);
    assert.equal(draft.clauses[0]?.kind, "prefix");
  });

  it("reports structural issues", () => {
    const draft = parseQueryDraft("(title: NOT");
    const codes = draft.issues.map((issue) => issue.code);
    assert.deepEqual(codes, [
      "dangling_field",
      "dangling_not",
      "unbalanced_parenthesis",
    ]);
    assert.match(draftIssuesToMessages(draft).join(" "), /Field scope/);
    const closing = parseQueryDraft("a)");
    assert.equal(closing.issues[0]?.code, "unbalanced_parenthesis");
  });

  it("serializes clauses back to text", () => {
    const draft = parseQueryDraft('title:sql -web "prepared statements" sec*');
    assert.equal(
      serializeClauses(draft.clauses),
      'title:sql -web "prepared statements" sec*',
    );
    assert.equal(serializeClause(draft.clauses[0]!), "title:sql");
  });

  it("edits clauses immutably", () => {
    const { clauses } = parseQueryDraft("sql web");
    assert.equal(withNegated(clauses, 0)[0]?.negated, true);
    assert.equal(withField(clauses, 1, "Tags")[1]?.field, "tags");
    assert.equal(withoutClause(clauses, 0).length, 1);
    assert.equal(withField(clauses, 0, null)[0]?.field, null);
  });

  it("normalizes field aliases", () => {
    assert.equal(normalizeField("tag"), "tags");
    assert.equal(normalizeField("Text"), "body");
    assert.equal(normalizeField("Target Host"), "target_host");
  });

  it("summarizes a query", () => {
    const summary = querySummary('title:sql -web "exact phrase" sec*');
    assert.deepEqual(summary.terms, ["sql", "web"]);
    assert.deepEqual(summary.phrases, ["exact phrase"]);
    assert.deepEqual(summary.prefixes, ["sec"]);
    assert.deepEqual(summary.fields, ["title"]);
    assert.equal(summary.negated, 1);
    assert.equal(summary.clauseCount, 4);
  });
});

describe("highlight", () => {
  it("highlights analyzed terms in text", () => {
    const spans = highlightTerms("Running the queries", ["run", "query"]);
    assert.deepEqual(spans, [
      { start: 0, end: 7, term: "run" },
      { start: 12, end: 19, term: "query" },
    ]);
    assert.deepEqual(highlightTerms("", ["x"]), []);
    assert.deepEqual(highlightTerms("text", []), []);
  });

  it("builds segments for terms", () => {
    const segments = segmentsForTerms("SQL notes", ["sql"]);
    assert.equal(segments[0]?.highlighted, true);
    assert.equal(segments[1]?.highlighted, false);
  });

  it("renders snippets", () => {
    const snippet = {
      text: "SQL injection notes",
      spans: [{ start: 0, end: 3, term: "sql" }],
      truncatedStart: true,
      truncatedEnd: true,
    };
    assert.equal(snippetPlainText(snippet), "…SQL injection notes…");
    assert.equal(snippetPlainText(snippet, ""), "SQL injection notes");
    assert.deepEqual(snippetTerms(snippet), ["sql"]);
    assert.equal(snippetSegments(snippet)[0]?.highlighted, true);
  });

  it("measures coverage and offsets", () => {
    const spans = [
      { start: 0, end: 2, term: "a" },
      { start: 2, end: 4, term: "b" },
    ];
    assert.equal(spanCoverage("abcd", spans), 1);
    assert.equal(spanCoverage("abcdefgh", spans), 0.5);
    assert.equal(spanCoverage("", spans), 0);
    assert.equal(spanAtOffset(spans, 3)?.term, "b");
    assert.equal(spanAtOffset(spans, 5), null);
  });
});

describe("facets", () => {
  it("groups facets by kind", () => {
    const groups = groupFacets(result().facets);
    assert.deepEqual(
      groups.map((group) => [group.kind, group.label, group.total]),
      [
        ["tag", "Tags", 3],
        ["field", "Fields", 1],
      ],
    );
  });

  it("reads selections and availability", () => {
    const selection: FacetSelection = { tag: ["web"], field: [] };
    assert.deepEqual(selectedValues(selection, FacetKind.TAG), ["web"]);
    assert.equal(isFacetSelected(selection, FacetKind.TAG, "web"), true);
    assert.equal(isFacetSelected(selection, FacetKind.TAG, "sqli"), false);
    assert.deepEqual(availableFacetValues(result().facets, FacetKind.TAG), [
      "web",
      "sqli",
    ]);
  });

  it("prunes selections that vanished from the facets", () => {
    const selection: FacetSelection = {
      tag: ["web", "gone"],
      field: ["target", "gone"],
    };
    assert.deepEqual(pruneFacetSelection(selection, result().facets), {
      tag: ["web"],
      field: ["target"],
    });
  });

  it("renders tag selections as query text", () => {
    assert.equal(facetSelectionToQuery(emptyFacetSelection()), "");
    assert.equal(facetSelectionToQuery({ tag: ["web"], field: [] }), "tag:web");
    assert.equal(
      facetSelectionToQuery({ tag: ["web", "sqli"], field: ["target"] }),
      "(tag:sqli OR tag:web)",
    );
    assert.equal(
      appendFacetQuery("sql", { tag: ["web"], field: [] }),
      "sql AND tag:web",
    );
    assert.equal(appendFacetQuery("", { tag: ["web"], field: [] }), "tag:web");
    assert.equal(appendFacetQuery("sql", emptyFacetSelection()), "sql");
  });

  it("filters hits by tag and field membership", () => {
    const hits = [hit(), hit({ docId: "n2", tags: ["recon"], fields: [] })];
    assert.equal(filterHits(hits, emptyFacetSelection()).length, 2);
    assert.deepEqual(
      filterHits(hits, { tag: ["web"], field: [] }).map((entry) => entry.docId),
      ["n1"],
    );
    assert.deepEqual(
      filterHits(hits, { tag: [], field: ["target"] }).map(
        (entry) => entry.docId,
      ),
      ["n1"],
    );
    assert.equal(filterHits(hits, { tag: ["missing"], field: [] }).length, 0);
  });

  it("computes facet shares", () => {
    assert.equal(facetShare({ value: "a", count: 1 }, 4), 0.25);
    assert.equal(facetShare({ value: "a", count: 1 }, 0), 0);
    assert.equal(facetShare({ value: "a", count: 9 }, 4), 1);
  });
});

describe("results", () => {
  it("paginates and clamps the page", () => {
    const items = Array.from({ length: 25 }, (_value, index) => index);
    const first = paginate(items, 1, 10);
    assert.deepEqual(first.items, [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]);
    assert.equal(first.pageCount, 3);
    assert.equal(first.hasNext, true);
    assert.equal(first.hasPrevious, false);
    const last = paginate(items, 99, 10);
    assert.equal(last.page, 3);
    assert.deepEqual(last.items, [20, 21, 22, 23, 24]);
    assert.equal(last.hasNext, false);
    assert.equal(last.hasPrevious, true);
    assert.equal(paginate([], 5, 10).page, 1);
  });

  it("computes score shares and ranked rows", () => {
    assert.equal(scoreShare(5, 10), 0.5);
    assert.equal(scoreShare(5, 0), 0);
    assert.equal(scoreShare(Number.NaN, 10), 0);
    const rows = rankedHits([
      hit({ docId: "a", score: 4 }),
      hit({ docId: "b", score: 1 }),
    ]);
    assert.deepEqual(
      rows.map((row) => [row.rank, row.hit.docId, row.share, row.scoreDelta]),
      [
        [1, "a", 1, 0],
        [2, "b", 0.25, 3],
      ],
    );
  });

  it("summarizes results", () => {
    const summary = summarizeResult(result(), 1);
    assert.equal(summary.query, "sql");
    assert.equal(summary.total, 1);
    assert.equal(summary.hasMore, false);
    assert.equal(summary.facetCount, 2);
    assert.equal(summarizeResult(result({ total: 5 }), 1).hasMore, true);
  });

  it("groups hits by tag and field", () => {
    const hits = [
      hit({ docId: "n1", tags: ["web", "sqli"], fields: ["target"] }),
      hit({ docId: "n2", tags: ["web"], fields: [] }),
      hit({ docId: "n3", tags: [], fields: [] }),
    ];
    assert.equal(groupHits(hits, GroupBy.NONE)[0]?.hits.length, 3);
    const byTag = groupHits(hits, GroupBy.TAG);
    assert.deepEqual(
      byTag.map((group) => [group.key, group.hits.length]),
      [
        ["(none)", 1],
        ["sqli", 1],
        ["web", 2],
      ],
    );
    const byField = groupHits(hits, GroupBy.FIELD);
    assert.deepEqual(
      byField.map((group) => [group.key, group.label]),
      [
        ["(none)", "No value"],
        ["target", "target"],
      ],
    );
  });

  it("moves selection with wraparound", () => {
    const hits = [hit({ docId: "a" }), hit({ docId: "b" })];
    assert.equal(nextSelectedId(hits, null, 1), "a");
    assert.equal(nextSelectedId(hits, "a", 1), "b");
    assert.equal(nextSelectedId(hits, "b", 1), "a");
    assert.equal(nextSelectedId(hits, "a", -1), "b");
    assert.equal(nextSelectedId([], "a", 1), null);
  });

  it("counts top matched terms and hit keys", () => {
    const hits = [
      hit({ docId: "a", matchedTerms: ["sql", "web"] }),
      hit({ docId: "b", matchedTerms: ["sql"] }),
    ];
    assert.deepEqual(topMatchedTerms(hits), [
      { term: "sql", count: 2 },
      { term: "web", count: 1 },
    ]);
    assert.equal(hitKey(hits[0]!), "a@1");
    assert.equal(hitMatchesField(hits[0]!, "title"), true);
    assert.equal(hitMatchesField(hits[0]!, "tags"), true);
    assert.equal(hitMatchesField(hits[0]!, "target"), true);
    assert.equal(hitMatchesField(hit({ tags: [], fields: [] }), "tags"), false);
  });
});

describe("stats", () => {
  const stats = {
    documentCount: 3,
    termCount: 12,
    postingCount: 30,
    totalTokens: 60,
    averageLength: 20,
    maxLength: 31,
    revision: 4,
    checksum: "abcdef0123456789",
  };

  it("derives health and ratios", () => {
    assert.equal(statsHealth(stats), "ready");
    assert.equal(statsHealth({ ...stats, documentCount: 0 }), "empty");
    assert.equal(postingsPerTerm(stats), 2.5);
    assert.equal(postingsPerTerm({ ...stats, termCount: 0 }), 0);
    assert.equal(tokensPerDocument(stats), 20);
    assert.equal(tokensPerDocument({ ...stats, documentCount: 0 }), 0);
    assert.equal(vocabularyRatio(stats), 0.2);
    assert.equal(vocabularyRatio({ ...stats, totalTokens: 0 }), 0);
  });

  it("formats rows and checksums", () => {
    const rows = statsRows(stats);
    assert.equal(rows.length, 7);
    assert.deepEqual(
      rows.map((row) => row.key),
      [
        "documents",
        "terms",
        "postings",
        "tokens",
        "average",
        "max",
        "revision",
      ],
    );
    assert.equal(shortChecksum(""), "none");
    assert.equal(shortChecksum("abcdef0123456789"), "abcdef012345");
    assert.equal(checksumMatches("abc", "abc"), true);
    assert.equal(checksumMatches("", ""), false);
    assert.match(statsFootnote(stats), /unique terms/);
    assert.match(statsFootnote({ ...stats, documentCount: 0 }), /No documents/);
  });

  it("computes facet distributions", () => {
    const facet: Facet = {
      name: "tags",
      kind: FacetKind.TAG,
      values: [
        { value: "a", count: 2 },
        { value: "b", count: 1 },
      ],
    };
    assert.deepEqual(facetDistribution(facet), [
      { value: "a", count: 2, share: 2 / 3 },
      { value: "b", count: 1, share: 1 / 3 },
    ]);
  });
});

describe("state", () => {
  const reduce = (
    core = initialSearchCore,
    ...actions: SearchConsoleAction[]
  ) => actions.reduce(applySearchAction, core);

  it("tracks query text and submission", () => {
    const typed = reduce(undefined, { type: "query/set", query: "sql" });
    assert.equal(typed.query, "sql");
    const submitted = applySearchAction(typed, { type: "query/submit" });
    assert.equal(submitted.submitted, "sql");
    assert.equal(submitted.status, SearchStatus.LOADING);
    assert.deepEqual(submitted.history, ["sql"]);
    const again = applySearchAction(submitted, {
      type: "query/submit",
      query: "sql",
    });
    assert.deepEqual(again.history, ["sql"]);
    const other = applySearchAction(again, {
      type: "query/submit",
      query: "xss",
    });
    assert.deepEqual(other.history, ["xss", "sql"]);
  });

  it("bounds history", () => {
    let core = initialSearchCore;
    for (let index = 0; index < 25; index += 1) {
      core = reduce(core, { type: "query/submit", query: `q${index}` });
    }
    assert.equal(core.history.length, 20);
    assert.equal(core.history[0], "q24");
  });

  it("records results and prunes facet selections", () => {
    const withFacet = reduce(undefined, {
      type: "facet/toggle",
      kind: FacetKind.TAG,
      value: "gone",
    });
    const ready = applySearchAction(withFacet, {
      type: "results/success",
      result: result(),
    });
    assert.equal(ready.status, SearchStatus.READY);
    assert.deepEqual(ready.facetSelection, { tag: [], field: [] });
    assert.equal(ready.selectedId, "n1");
  });

  it("keeps an existing selection when it survives", () => {
    const selected = reduce(undefined, { type: "selection/set", id: "n1" });
    const ready = applySearchAction(selected, {
      type: "results/success",
      result: result(),
    });
    assert.equal(ready.selectedId, "n1");
  });

  it("records errors and loading", () => {
    const loading = reduce(undefined, { type: "results/loading" });
    assert.equal(loading.status, SearchStatus.LOADING);
    const failed = applySearchAction(loading, {
      type: "results/error",
      message: "boom",
    });
    assert.equal(failed.status, SearchStatus.ERROR);
    assert.equal(failed.error, "boom");
    assert.equal(failed.result, null);
  });

  it("stores stats", () => {
    const stats = {
      documentCount: 1,
      termCount: 2,
      postingCount: 3,
      totalTokens: 4,
      averageLength: 4,
      maxLength: 4,
      revision: 1,
      checksum: "ab",
    };
    assert.equal(
      reduce(undefined, { type: "stats/success", stats }).stats?.termCount,
      2,
    );
  });

  it("toggles and clears facets", () => {
    const one = reduce(
      undefined,
      { type: "facet/toggle", kind: FacetKind.TAG, value: "web" },
      { type: "facet/toggle", kind: FacetKind.FIELD, value: "target" },
    );
    assert.equal(facetSelectionCount(one.facetSelection), 2);
    const cleared = applySearchAction(one, {
      type: "facet/clear",
      kind: FacetKind.TAG,
    });
    assert.deepEqual(cleared.facetSelection, { tag: [], field: ["target"] });
    const all = applySearchAction(cleared, { type: "facet/clear" });
    assert.deepEqual(all.facetSelection, { tag: [], field: [] });
  });

  it("moves selection and changes pages", () => {
    const ready = reduce(undefined, {
      type: "results/success",
      result: result({ hits: [hit({ docId: "a" }), hit({ docId: "b" })] }),
    });
    const moved = applySearchAction(ready, {
      type: "selection/move",
      delta: 1,
    });
    assert.equal(moved.selectedId, "b");
    const wrapped = applySearchAction(moved, {
      type: "selection/move",
      delta: 1,
    });
    assert.equal(wrapped.selectedId, "a");
    assert.equal(
      applySearchAction(wrapped, { type: "page/set", page: 0 }).page,
      1,
    );
    assert.equal(
      applySearchAction(wrapped, { type: "page/size", perPage: 5 }).perPage,
      5,
    );
  });

  it("clamps limit and snippet settings", () => {
    const core = reduce(
      undefined,
      { type: "limit/set", limit: 999 },
      { type: "snippet/set", snippetLength: 4 },
    );
    assert.equal(core.limit, 100);
    assert.equal(core.snippetLength, 16);
  });

  it("changes ranking and grouping", () => {
    const core = reduce(
      undefined,
      {
        type: "ranking/set",
        ranking: { ...initialSearchCore.ranking, mode: RankingMode.TFIDF },
      },
      { type: "group/set", groupBy: GroupBy.TAG },
    );
    assert.equal(core.ranking.mode, RankingMode.TFIDF);
    assert.equal(core.groupBy, GroupBy.TAG);
  });

  it("recalls and clears history", () => {
    const submitted = reduce(
      undefined,
      { type: "query/submit", query: "sql" },
      { type: "query/submit", query: "xss" },
    );
    assert.equal(
      applySearchAction(submitted, { type: "history/recall", index: 1 }).query,
      "sql",
    );
    assert.equal(
      applySearchAction(submitted, { type: "history/recall", index: 9 }).query,
      submitted.query,
    );
    assert.deepEqual(
      applySearchAction(submitted, { type: "history/clear" }).history,
      [],
    );
  });

  it("clears the query but keeps settings and stats", () => {
    const stats = {
      documentCount: 1,
      termCount: 1,
      postingCount: 1,
      totalTokens: 1,
      averageLength: 1,
      maxLength: 1,
      revision: 1,
      checksum: "x",
    };
    const core = reduce(
      undefined,
      { type: "stats/success", stats },
      { type: "query/submit", query: "sql" },
      { type: "query/clear" },
    );
    assert.equal(core.query, "");
    assert.equal(core.result, null);
    assert.equal(core.stats, stats);
    assert.deepEqual(core.history, ["sql"]);
  });

  it("selects derived views", () => {
    const core = reduce(undefined, {
      type: "results/success",
      result: result(),
    });
    assert.equal(selectVisibleHits(core).length, 1);
    assert.equal(selectPage(core).items.length, 1);
    assert.equal(selectSelectedHit(core)?.docId, "n1");
    assert.equal(selectActiveFacetCount(core), 0);
    assert.equal(selectHasResults(core), true);
  });

  it("creates a store with initial overrides", () => {
    const store = createSearchConsoleStore({ query: "seed" });
    assert.equal(store.getState().query, "seed");
    store.getState().dispatch({ type: "query/submit" });
    assert.equal(store.getState().submitted, "seed");
  });
});

describe("api", () => {
  it("round-trips metadata", () => {
    const meta = apiMetaFromWire(
      apiMetaToWire({
        requestId: "req-1",
        page: 2,
        perPage: 10,
        total: 11,
        etag: 'W/"x"',
        version: "6.0",
      }),
    );
    assert.equal(meta.requestId, "req-1");
    assert.equal(meta.page, 2);
    assert.equal(meta.perPage, 10);
    assert.equal(meta.total, 11);
    assert.equal(meta.etag, 'W/"x"');
    assert.equal(apiMetaFromWire(undefined).version, "6.0");
  });

  it("parses envelopes and failures", () => {
    const parsed = parseEnvelope(envelope({ ok: true }));
    assert.deepEqual(parsed.data, { ok: true });
    assert.equal(parsed.meta.requestId, "req-000001");
    assert.throws(() => parseEnvelope({ meta: {} }), /data field/);
    assert.throws(() => parseEnvelope(null), /must be an object/);
    const failure = parseFailure({
      error: { code: "not_found", message: "Missing", details: { path: "id" } },
      meta: { request_id: "r" },
    });
    assert.equal(failure.error.code, "not_found");
    assert.equal(failure.error.details.path, "id");
    assert.equal(failure.meta.requestId, "r");
    assert.throws(() => parseFailure({ meta: {} }), /error/);
  });

  it("decodes wire models", () => {
    assert.deepEqual(
      validationIssueFromWire({ code: "x", message: "y", path: "z" }),
      {
        code: "x",
        message: "y",
        path: "z",
      },
    );
    const snippet = snippetFromWire({
      text: "abc",
      spans: [{ start: 0, end: 3, term: "a" }],
      truncated_start: true,
    });
    assert.equal(snippet.truncatedStart, true);
    assert.equal(snippet.spans[0]?.term, "a");
    const decodedHit = hitFromWire({
      doc_id: "n1",
      title: "T",
      score: 2,
      matched_terms: ["sql"],
      tags: ["web"],
      fields: ["target"],
      snippet: { text: "sql", spans: [] },
      breakdown: { bm25: 1, title: 1, total: 2 },
      revision: 2,
    });
    assert.equal(decodedHit.docId, "n1");
    assert.equal(decodedHit.breakdown.total, 2);
    assert.equal(decodedHit.revision, 2);
    const decodedFacet = facetFromWire({
      name: "tags",
      kind: "tag",
      values: [{ value: "web", count: 2 }],
    });
    assert.equal(decodedFacet.kind, FacetKind.TAG);
    assert.equal(decodedFacet.values[0]?.count, 2);
    const decodedResult = resultFromWire({
      query: "sql",
      hits: [],
      total: 0,
      facets: [],
      suggestions: ["xss"],
      revision: 1,
    });
    assert.deepEqual(decodedResult.suggestions, ["xss"]);
    const stats = statsFromWire({ document_count: 2, term_count: 3 });
    assert.equal(stats.documentCount, 2);
    assert.equal(stats.termCount, 3);
    const document = documentFromWire({
      id: "n1",
      title: "T",
      tags: ["a"],
      fields: { k: "v", n: 5 },
      revision: 2,
      sequence: 3,
    });
    assert.deepEqual(document.fields, { k: "v" });
    assert.equal(document.sequence, 3);
    assert.equal(suggestionFromWire({ term: "x", distance: 1 }).distance, 1);
  });

  it("encodes ranking and query options", () => {
    const ranking = {
      mode: RankingMode.TFIDF,
      k1: 2,
      b: 0.5,
      titleBoost: 3,
      tagBoost: 1,
      fieldBoost: 1,
    };
    const wire = rankingToWire(ranking);
    assert.equal(wire.mode, "tfidf");
    assert.equal(wire.title_boost, 3);
    assert.deepEqual(rankingFromWire(wire), ranking);
    const options = queryOptionsToWire({ limit: 5, ranking });
    assert.equal(options.limit, 5);
    assert.deepEqual(options.facet_kinds, ["tag", "field"]);
    assert.deepEqual(documentInputToWire({ id: "n1", title: "T" }), {
      id: "n1",
      title: "T",
      body: "",
      tags: [],
      fields: {},
    });
  });

  it("calls routes through a transport", async () => {
    const calls: Request[] = [];
    const transport: Transport = async (request) => {
      calls.push(request);
      const body = (await request.json()) as Record<string, unknown>;
      assert.equal(body.query, "sql");
      assert.equal(body.limit, 5);
      return jsonResponse(
        envelope({
          query: "sql",
          hits: [],
          total: 0,
          facets: [],
          suggestions: [],
          revision: 2,
        }),
      );
    };
    const client = new SearchClient({
      transport,
      baseUrl: "http://loopback/v6/",
    });
    const reply = await client.query("sql", { limit: 5 });
    assert.equal(reply.data.query, "sql");
    assert.equal(calls.length, 1);
    assert.equal(calls[0]?.url, "http://loopback/v6/search.query");
    assert.equal(calls[0]?.method, "POST");
    assert.equal(calls[0]?.headers.get("x-request-id"), "web-000001");
    assert.equal(client.nextRequestId(), "web-000002");
    assert.equal(
      client.requestUrl(SearchRoute.HEALTH),
      "http://loopback/v6/search.health",
    );
  });

  it("calls document and stats routes", async () => {
    const seen: string[] = [];
    const transport: Transport = async (request) => {
      seen.push(request.url);
      if (request.url.endsWith("search.stats")) {
        return jsonResponse(envelope({ document_count: 2, revision: 3 }));
      }
      if (request.url.endsWith("search.document.list")) {
        const body = (await request.json()) as Record<string, unknown>;
        assert.equal(body.page, 2);
        assert.equal(body.per_page, 10);
        return jsonResponse(
          envelope([{ id: "n1", title: "T", revision: 1, sequence: 1 }], {
            page: 2,
            per_page: 10,
            total: 11,
          }),
        );
      }
      if (request.url.endsWith("search.document.delete")) {
        return jsonResponse(envelope({ id: "n1", deleted: true }));
      }
      const body = (await request.json()) as Record<string, unknown>;
      return jsonResponse(
        envelope({
          id: body.id,
          title: body.title ?? "Patched",
          revision: 2,
          sequence: 2,
        }),
        201,
      );
    };
    const client = new SearchClient({ transport });
    assert.equal((await client.stats()).data.documentCount, 2);
    const listed = await client.listDocuments(2, 10);
    assert.equal(listed.data.documents.length, 1);
    assert.equal(listed.data.page, 2);
    assert.equal(listed.data.total, 11);
    const added = await client.addDocument({ id: "n1", title: "T" });
    assert.equal(added.data.revision, 2);
    const updated = await client.updateDocument("n1", { title: "Patched" });
    assert.equal(updated.data.title, "Patched");
    const removed = await client.removeDocument("n1");
    assert.deepEqual(removed.data, { id: "n1", deleted: true });
    assert.equal(seen.length, 5);
  });

  it("calls suggest, facets and validation routes", async () => {
    const transport: Transport = async (request) => {
      if (request.url.endsWith("search.suggest")) {
        return jsonResponse(
          envelope({
            term: "inj",
            suggestions: [{ term: "injection", distance: 1 }],
          }),
        );
      }
      if (request.url.endsWith("search.facets")) {
        return jsonResponse(
          envelope({
            query: "sql",
            facets: [{ name: "tags", kind: "tag", values: [] }],
          }),
        );
      }
      return jsonResponse(
        envelope({ ok: true, document_count: 1, issues: [] }),
      );
    };
    const client = new SearchClient({ transport });
    assert.equal(
      (await client.suggest("inj")).data.suggestions[0]?.term,
      "injection",
    );
    assert.equal(
      (await client.facets("sql")).data.facets[0]?.kind,
      FacetKind.TAG,
    );
    const validation = await client.validate();
    assert.equal(validation.data.ok, true);
    assert.equal(validation.data.documentCount, 1);
  });

  it("round-trips snapshots", async () => {
    const payload: SnapshotPayload = {
      schema: "search.v1",
      revision: 2,
      documents: [],
      checksum: "abc",
    };
    const transport: Transport = async (request) => {
      if (request.url.endsWith("search.snapshot"))
        return jsonResponse(envelope(payload));
      const body = (await request.json()) as Record<string, unknown>;
      assert.equal(body.checksum, "abc");
      return jsonResponse(envelope({ restored: 2, revision: 2 }));
    };
    const client = new SearchClient({ transport });
    const snapshot = await client.snapshot();
    assert.equal(snapshot.data.revision, 2);
    const receipt = await client.restore(snapshot.data);
    assert.deepEqual(receipt.data, { restored: 2, revision: 2 });
  });

  it("maps failures to typed errors", async () => {
    const transport: Transport = async () =>
      jsonResponse(
        {
          error: {
            code: "not_found",
            message: "Missing resource",
            details: { path: "id" },
          },
          meta: { request_id: "req-9" },
        },
        404,
      );
    const client = new SearchClient({ transport });
    await assert.rejects(
      () => client.getDocument("missing"),
      (error: unknown) => {
        assert.ok(error instanceof SearchClientError);
        assert.equal(error.code, "not_found");
        assert.equal(error.status, 404);
        assert.equal(error.details.path, "id");
        return true;
      },
    );
  });

  it("rejects malformed replies", async () => {
    const notJson: Transport = async () =>
      new Response("nope", { status: 200 });
    await assert.rejects(
      () => new SearchClient({ transport: notJson }).health(),
      /not JSON/,
    );
    const badEnvelope: Transport = async () => jsonResponse({ meta: {} });
    await assert.rejects(
      () => new SearchClient({ transport: badEnvelope }).health(),
      /data field/,
    );
  });

  it("decodes health", async () => {
    const transport: Transport = async () =>
      jsonResponse(
        envelope({
          status: "ok",
          document_count: 3,
          term_count: 9,
          posting_count: 12,
          revision: 4,
          checksum: "ab",
          analyzer: { stem: true },
        }),
      );
    const health = await new SearchClient({ transport }).health();
    assert.equal(health.data.documentCount, 3);
    assert.equal(health.data.analyzer.stem, true);
  });
});
