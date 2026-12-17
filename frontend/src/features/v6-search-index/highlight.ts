/**
 * Highlight helpers shared by the result list and the snippet renderer.
 *
 * The backend returns highlight ranges, never HTML. The console keeps that
 * contract: ranges are merged, clipped and finally converted into React text
 * nodes. `highlightTerms` re-analyzes short strings (titles, tags) with the
 * same analyzer rules so a search for `queries` marks `query` in a title.
 */

import { analyzeTokens, type AnalyzerOptions } from "./analyzer";
import {
  mergeSpans,
  spanSegments,
  type HighlightSpan,
  type Snippet,
  type TextSegment,
} from "./types";

export function highlightTerms(
  text: string,
  terms: readonly string[],
  options: AnalyzerOptions = {},
): readonly HighlightSpan[] {
  if (!text || terms.length === 0) return [];
  const wanted = new Set(terms);
  const spans: HighlightSpan[] = [];
  for (const token of analyzeTokens(text, options)) {
    if (wanted.has(token.term)) {
      spans.push({ start: token.start, end: token.end, term: token.term });
    }
  }
  return mergeSpans(spans);
}

export function segmentsForTerms(
  text: string,
  terms: readonly string[],
  options: AnalyzerOptions = {},
): readonly TextSegment[] {
  return spanSegments(text, highlightTerms(text, terms, options));
}

export function snippetSegments(snippet: Snippet): readonly TextSegment[] {
  return spanSegments(snippet.text, snippet.spans);
}

export function spanCoverage(
  text: string,
  spans: readonly HighlightSpan[],
): number {
  if (!text) return 0;
  const covered = mergeSpans(spans).reduce(
    (total, span) =>
      total +
      Math.max(0, Math.min(span.end, text.length) - Math.max(span.start, 0)),
    0,
  );
  return covered / text.length;
}

export function spanAtOffset(
  spans: readonly HighlightSpan[],
  offset: number,
): HighlightSpan | null {
  for (const span of spans) {
    if (offset >= span.start && offset < span.end) return span;
  }
  return null;
}

export function snippetPlainText(snippet: Snippet, ellipsis = "…"): string {
  const prefix = snippet.truncatedStart ? ellipsis : "";
  const suffix = snippet.truncatedEnd ? ellipsis : "";
  return `${prefix}${snippet.text}${suffix}`;
}

export function snippetTerms(snippet: Snippet): readonly string[] {
  const terms: string[] = [];
  for (const span of snippet.spans) {
    if (span.term && !terms.includes(span.term)) terms.push(span.term);
  }
  return terms;
}
