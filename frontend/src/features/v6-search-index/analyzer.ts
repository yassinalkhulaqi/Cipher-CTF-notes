/**
 * Deterministic text analysis mirroring the Python analyzer.
 *
 * The console uses the analyzer for three jobs: previewing which terms a
 * query will search, breaking query text into editable clauses, and matching
 * highlighted terms inside snippets. It never indexes documents locally - the
 * Python service owns the index - but it must agree with it token for token,
 * which is why the tokenizer rules are duplicated here exactly.
 */

export const DEFAULT_STOP_WORDS: ReadonlySet<string> = new Set([
  "a",
  "an",
  "and",
  "are",
  "as",
  "at",
  "be",
  "been",
  "but",
  "by",
  "can",
  "did",
  "do",
  "does",
  "for",
  "from",
  "had",
  "has",
  "have",
  "he",
  "her",
  "his",
  "how",
  "if",
  "in",
  "into",
  "is",
  "it",
  "its",
  "just",
  "me",
  "my",
  "no",
  "not",
  "of",
  "on",
  "or",
  "our",
  "out",
  "she",
  "so",
  "than",
  "that",
  "the",
  "their",
  "them",
  "then",
  "there",
  "these",
  "they",
  "this",
  "to",
  "too",
  "up",
  "us",
  "was",
  "we",
  "were",
  "what",
  "when",
  "where",
  "which",
  "who",
  "why",
  "will",
  "with",
  "you",
  "your",
]);

export interface AnalyzerOptions {
  readonly stopWords?: ReadonlySet<string>;
  readonly minLength?: number;
  readonly maxLength?: number;
  readonly stem?: boolean;
  readonly splitCamel?: boolean;
}

export interface AnalyzedToken {
  readonly term: string;
  readonly position: number;
  readonly start: number;
  readonly end: number;
}

const TOKEN_PATTERN = /[^\W_]+(?:[_-][^\W_]+)*/gu;
const RUN_PATTERN = /[^_-]+/g;
const DIGITS = /^\d+$/;

interface Piece {
  readonly text: string;
  readonly start: number;
  readonly end: number;
}

function isUpper(value: string): boolean {
  return value >= "A" && value <= "Z";
}

function isLowerOrDigit(value: string): boolean {
  return (value >= "a" && value <= "z") || (value >= "0" && value <= "9");
}

function camelPieces(run: string): readonly Piece[] {
  const pieces: Piece[] = [];
  let start = 0;
  for (let index = 1; index < run.length; index += 1) {
    const previous = run[index - 1];
    const current = run[index];
    const next = run[index + 1] ?? "";
    const boundary =
      (isLowerOrDigit(previous) && isUpper(current)) ||
      (isUpper(previous) && isUpper(current) && next >= "a" && next <= "z");
    if (boundary) {
      pieces.push({ text: run.slice(start, index), start, end: index });
      start = index;
    }
  }
  pieces.push({ text: run.slice(start), start, end: run.length });
  return pieces.filter((piece) => piece.text.length > 0);
}

function identifierPieces(
  segment: string,
  splitCamel: boolean,
): readonly Piece[] {
  const pieces: Piece[] = [];
  for (const match of segment.matchAll(RUN_PATTERN)) {
    const run = match[0];
    const base = match.index ?? 0;
    if (!splitCamel) {
      pieces.push({ text: run, start: base, end: base + run.length });
      continue;
    }
    for (const piece of camelPieces(run)) {
      pieces.push({
        text: piece.text,
        start: base + piece.start,
        end: base + piece.end,
      });
    }
  }
  return pieces;
}

export function splitIdentifier(token: string): readonly string[] {
  return identifierPieces(token, true).map((piece) => piece.text.toLowerCase());
}

/** Conservative English plural/`ing` stemmer matching the Python rules. */
export function stem(term: string): string {
  if (term.length < 4 || DIGITS.test(term)) return term;
  if (term.endsWith("ies") && term.length > 4) {
    return `${term.slice(0, -3)}y`;
  }
  for (const suffix of ["sses", "xes", "ches", "shes"]) {
    if (term.endsWith(suffix)) return term.slice(0, -2);
  }
  if (term.endsWith("ing") && term.length >= 6) {
    const base = term.slice(0, -3);
    if (base.length >= 3) {
      const last = base[base.length - 1];
      const previous = base[base.length - 2];
      if (last === previous && !"aeiou".includes(last)) {
        return base.slice(0, -1);
      }
      return base;
    }
  }
  if (term.endsWith("s") && !/(ss|us|is)$/.test(term) && term.length > 3) {
    return term.slice(0, -1);
  }
  return term;
}

interface RawPiece {
  readonly text: string;
  readonly start: number;
  readonly end: number;
}

/** Raw token pieces with offsets, before stop-word and length filtering. */
export function tokenize(
  text: string,
  options: AnalyzerOptions = {},
): readonly RawPiece[] {
  const splitCamel = options.splitCamel ?? true;
  const pieces: RawPiece[] = [];
  for (const match of text.matchAll(TOKEN_PATTERN)) {
    const segment = match[0];
    const base = match.index ?? 0;
    for (const piece of identifierPieces(segment, splitCamel)) {
      pieces.push({
        text: piece.text.toLowerCase(),
        start: base + piece.start,
        end: base + piece.end,
      });
    }
  }
  return pieces;
}

export function analyzeTokens(
  text: string,
  options: AnalyzerOptions = {},
): readonly AnalyzedToken[] {
  const stopWords = options.stopWords ?? DEFAULT_STOP_WORDS;
  const minLength = options.minLength ?? 1;
  const maxLength = options.maxLength ?? 64;
  const useStem = options.stem ?? true;
  const tokens: AnalyzedToken[] = [];
  let position = 0;
  for (const piece of tokenize(text, options)) {
    const term = useStem ? stem(piece.text) : piece.text;
    if (
      !term ||
      stopWords.has(term) ||
      term.length < minLength ||
      term.length > maxLength
    ) {
      continue;
    }
    tokens.push({ term, position, start: piece.start, end: piece.end });
    position += 1;
  }
  return tokens;
}

export function analyzeTerms(
  text: string,
  options: AnalyzerOptions = {},
): readonly string[] {
  return analyzeTokens(text, options).map((token) => token.term);
}

export function termSet(
  text: string,
  options: AnalyzerOptions = {},
): ReadonlySet<string> {
  return new Set(analyzeTerms(text, options));
}

export function prefixOf(text: string): string {
  const tokens = tokenize(text.toLowerCase());
  return tokens.length
    ? tokens[tokens.length - 1].text
    : text.trim().toLowerCase();
}

export function termFrequencies(
  terms: readonly string[],
): ReadonlyMap<string, number> {
  const counts = new Map<string, number>();
  for (const term of terms) {
    counts.set(term, (counts.get(term) ?? 0) + 1);
  }
  return counts;
}

export function termPositions(
  terms: readonly string[],
): ReadonlyMap<string, readonly number[]> {
  const positions = new Map<string, number[]>();
  terms.forEach((term, position) => {
    const entries = positions.get(term) ?? [];
    entries.push(position);
    positions.set(term, entries);
  });
  return positions;
}
