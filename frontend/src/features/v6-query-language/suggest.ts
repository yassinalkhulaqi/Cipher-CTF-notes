/**
 * Completion suggestions derived from a field vocabulary.
 *
 * A bare prefix proposes both field names and values; once the user commits to
 * a field with `:` or `=`, only that field's values are proposed and only
 * prefix matches are kept.
 */

import {
  MAX_SUGGESTIONS,
  type FieldVocabulary,
  type Suggestion,
} from "./types";

export interface SplitPrefix {
  readonly fieldPart: string;
  readonly valuePart: string;
  readonly explicit: boolean;
}

/** Split a prefix into field and value parts. */
export function splitPrefix(prefix: string): SplitPrefix {
  const text = prefix.trim();
  const colon = text.indexOf(":");
  if (colon >= 0) {
    return {
      fieldPart: text.slice(0, colon).trim(),
      valuePart: text.slice(colon + 1).trim(),
      explicit: true,
    };
  }
  const equals = text.indexOf("=");
  if (equals >= 0) {
    const tail = text
      .slice(equals + 1)
      .trim()
      .replace(/^["']/, "")
      .replace(/["']$/, "");
    return {
      fieldPart: text.slice(0, equals).trim(),
      valuePart: tail,
      explicit: true,
    };
  }
  return { fieldPart: text, valuePart: text, explicit: false };
}

/** Sort and de-duplicate vocabulary entries deterministically. */
export function normalizeVocabulary(
  vocabulary: FieldVocabulary,
): FieldVocabulary {
  const normalized: Record<string, readonly string[]> = {};
  for (const name of Object.keys(vocabulary).sort(compareText)) {
    const seen = new Map<string, string>();
    for (const value of vocabulary[name]) {
      const trimmed = value.trim();
      if (trimmed && !seen.has(trimmed)) seen.set(trimmed, trimmed);
    }
    normalized[name] = [...seen.values()].sort(
      (left, right) =>
        compareText(left.toLowerCase(), right.toLowerCase()) ||
        compareText(left, right),
    );
  }
  return normalized;
}

function compareText(left: string, right: string): number {
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

/** Score a completion candidate: 3 prefix, 2 segment prefix, 1 contains. */
export function scoreCandidate(
  candidate: string,
  needle: string,
  segments = false,
): number {
  const folded = candidate.toLowerCase();
  const target = needle.toLowerCase();
  if (!target) return 1;
  if (folded.startsWith(target)) return 3;
  if (segments && folded.split(".").some((part) => part.startsWith(target)))
    return 2;
  if (folded.includes(target)) return 1;
  return 0;
}

/** Build ordered suggestions for a query prefix. */
export function suggestFromVocabulary(
  vocabulary: FieldVocabulary,
  prefix: string,
  limit = 10,
): readonly Suggestion[] {
  if (!Number.isInteger(limit) || limit < 1)
    throw new RangeError("limit must be positive");
  const capped = Math.min(limit, MAX_SUGGESTIONS);
  const normalized = normalizeVocabulary(vocabulary);
  const { fieldPart, valuePart, explicit } = splitPrefix(prefix);
  const suggestions: Suggestion[] = [];
  if (!explicit) {
    for (const name of Object.keys(normalized)) {
      const score = scoreCandidate(name, fieldPart, true);
      if (score > 0) suggestions.push(fieldSuggestion(name, score));
    }
  }
  for (const name of Object.keys(normalized)) {
    if (explicit && name.toLowerCase() !== fieldPart.toLowerCase()) continue;
    if (!explicit && !valuePart) continue;
    for (const value of normalized[name]) {
      const score = scoreCandidate(value, valuePart);
      if (explicit && valuePart && score < 3) continue;
      if (score > 0) suggestions.push(valueSuggestion(name, value, score));
    }
  }
  return suggestions
    .sort(
      (left, right) =>
        right.score - left.score ||
        compareText(left.label.toLowerCase(), right.label.toLowerCase()) ||
        compareText(left.field, right.field) ||
        compareText(left.value ?? "", right.value ?? ""),
    )
    .slice(0, capped);
}

function fieldSuggestion(field: string, score: number): Suggestion {
  return {
    field,
    kind: "field",
    value: null,
    label: field,
    insertText: field,
    score,
  };
}

function valueSuggestion(
  field: string,
  value: string,
  score: number,
): Suggestion {
  return {
    field,
    kind: "value",
    value,
    label: `${field}: ${value}`,
    insertText: `${field} = "${value}"`,
    score,
  };
}
