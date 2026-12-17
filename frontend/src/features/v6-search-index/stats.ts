/**
 * Formatting and derivations for the index statistics panel.
 */

import {
  formatCount,
  formatPercent,
  type Facet,
  type IndexStats,
} from "./types";

export type StatsHealth = "empty" | "ready";

export interface StatsRow {
  readonly key: string;
  readonly label: string;
  readonly value: string;
  readonly hint: string;
}

export function statsHealth(stats: IndexStats): StatsHealth {
  return stats.documentCount > 0 ? "ready" : "empty";
}

export function postingsPerTerm(stats: IndexStats): number {
  if (stats.termCount <= 0) return 0;
  return stats.postingCount / stats.termCount;
}

export function tokensPerDocument(stats: IndexStats): number {
  if (stats.documentCount <= 0) return 0;
  return stats.totalTokens / stats.documentCount;
}

export function statsRows(stats: IndexStats): readonly StatsRow[] {
  return [
    {
      key: "documents",
      label: "Documents",
      value: formatCount(stats.documentCount),
      hint: "Indexed documents in the journal",
    },
    {
      key: "terms",
      label: "Terms",
      value: formatCount(stats.termCount),
      hint: "Distinct analyzed terms",
    },
    {
      key: "postings",
      label: "Postings",
      value: formatCount(stats.postingCount),
      hint: "Term/document/field entries",
    },
    {
      key: "tokens",
      label: "Tokens",
      value: formatCount(stats.totalTokens),
      hint: "Total tokens across every field",
    },
    {
      key: "average",
      label: "Average length",
      value: stats.averageLength.toFixed(1),
      hint: "Mean tokens per document",
    },
    {
      key: "max",
      label: "Longest document",
      value: formatCount(stats.maxLength),
      hint: "Token count of the largest document",
    },
    {
      key: "revision",
      label: "Revision",
      value: formatCount(stats.revision),
      hint: "Monotonic journal sequence",
    },
  ];
}

export function shortChecksum(checksum: string, length = 12): string {
  if (!checksum) return "none";
  return checksum.slice(0, length);
}

export function checksumMatches(left: string, right: string): boolean {
  return Boolean(left) && left === right;
}

export function facetDistribution(
  facet: Facet,
): readonly { value: string; count: number; share: number }[] {
  const total = facet.values.reduce((sum, value) => sum + value.count, 0);
  return facet.values.map((value) => ({
    value: value.value,
    count: value.count,
    share: total > 0 ? value.count / total : 0,
  }));
}

export function vocabularyRatio(stats: IndexStats): number {
  if (stats.totalTokens <= 0) return 0;
  return Math.min(1, stats.termCount / stats.totalTokens);
}

export function statsFootnote(stats: IndexStats): string {
  if (statsHealth(stats) === "empty") {
    return "No documents indexed yet.";
  }
  const density = formatPercent(stats.termCount, stats.totalTokens);
  return `${shortChecksum(stats.checksum)} · ${density} unique terms`;
}
