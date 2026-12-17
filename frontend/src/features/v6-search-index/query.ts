/**
 * Editable query model for the search console.
 *
 * The console edits a query as a flat list of clauses instead of raw text:
 * each clause knows its field scope, negation, wildcard kind and source
 * position. `parseQueryDraft` turns text into clauses (reporting structural
 * problems as issues instead of throwing) and `serializeClauses` renders the
 * list back into the canonical text accepted by the Python parser.
 *
 * The draft grammar is intentionally a subset of the backend grammar: boolean
 * operators and parentheses are preserved in the raw text but flatten into
 * clauses, which is all the chip editor needs.
 */

import { analyzeTerms, prefixOf } from "./analyzer";

export const ClauseKind = {
  TERM: "term",
  PHRASE: "phrase",
  PREFIX: "prefix",
} as const;
export type ClauseKind = (typeof ClauseKind)[keyof typeof ClauseKind];

export const LexemeKind = {
  WORD: "word",
  PHRASE: "phrase",
  LPAREN: "lparen",
  RPAREN: "rparen",
  AND: "and",
  OR: "or",
  NOT: "not",
} as const;
export type LexemeKind = (typeof LexemeKind)[keyof typeof LexemeKind];

export interface QueryLexeme {
  readonly kind: LexemeKind;
  readonly text: string;
  readonly position: number;
}

export interface QueryClause {
  readonly kind: ClauseKind;
  readonly text: string;
  readonly field: string | null;
  readonly negated: boolean;
  readonly position: number;
}

export interface QueryIssue {
  readonly code: string;
  readonly message: string;
  readonly position: number;
}

export interface QueryDraft {
  readonly clauses: readonly QueryClause[];
  readonly issues: readonly QueryIssue[];
  readonly depth: number;
}

export interface QuerySummary {
  readonly terms: readonly string[];
  readonly phrases: readonly string[];
  readonly prefixes: readonly string[];
  readonly fields: readonly string[];
  readonly negated: number;
  readonly clauseCount: number;
}

const KEYWORDS: Readonly<Record<string, LexemeKind>> = {
  and: LexemeKind.AND,
  or: LexemeKind.OR,
  not: LexemeKind.NOT,
};

const FIELD_ALIASES: Readonly<Record<string, string>> = {
  tag: "tags",
  text: "body",
};

export function normalizeField(raw: string): string {
  const candidate = raw.trim().toLowerCase().replace(/\s+/g, "_");
  return FIELD_ALIASES[candidate] ?? candidate;
}

export function lexQuery(text: string): readonly QueryLexeme[] {
  const lexemes: QueryLexeme[] = [];
  let position = 0;
  while (position < text.length) {
    const character = text[position];
    if (/\s/.test(character)) {
      position += 1;
      continue;
    }
    if (character === "(" || character === ")") {
      lexemes.push({
        kind: character === "(" ? LexemeKind.LPAREN : LexemeKind.RPAREN,
        text: character,
        position,
      });
      position += 1;
      continue;
    }
    if (character === '"') {
      const closing = text.indexOf('"', position + 1);
      if (closing < 0) {
        lexemes.push({
          kind: LexemeKind.PHRASE,
          text: text.slice(position + 1),
          position,
        });
        break;
      }
      lexemes.push({
        kind: LexemeKind.PHRASE,
        text: text.slice(position + 1, closing),
        position,
      });
      position = closing + 1;
      continue;
    }
    if (text.startsWith("&&", position) || text.startsWith("||", position)) {
      lexemes.push({
        kind: text.startsWith("&&", position) ? LexemeKind.AND : LexemeKind.OR,
        text: text.slice(position, position + 2),
        position,
      });
      position += 2;
      continue;
    }
    if (
      (character === "-" || character === "!") &&
      position + 1 < text.length &&
      !/\s/.test(text[position + 1])
    ) {
      lexemes.push({ kind: LexemeKind.NOT, text: character, position });
      position += 1;
      continue;
    }
    const start = position;
    while (
      position < text.length &&
      !/\s/.test(text[position]) &&
      !'()"'.includes(text[position])
    ) {
      position += 1;
    }
    const word = text.slice(start, position);
    lexemes.push({
      kind: KEYWORDS[word.toLowerCase()] ?? LexemeKind.WORD,
      text: word,
      position: start,
    });
  }
  return lexemes;
}

export function parseQueryDraft(text: string): QueryDraft {
  const lexemes = lexQuery(text);
  const clauses: QueryClause[] = [];
  const issues: QueryIssue[] = [];
  let pendingField: string | null = null;
  let pendingFieldPosition = 0;
  let pendingNegated = false;
  let pendingNegationPosition = 0;
  let depth = 0;
  const reset = (): void => {
    pendingField = null;
    pendingNegated = false;
  };
  for (const lexeme of lexemes) {
    switch (lexeme.kind) {
      case LexemeKind.LPAREN:
        depth += 1;
        break;
      case LexemeKind.RPAREN:
        depth -= 1;
        if (depth < 0) {
          issues.push({
            code: "unbalanced_parenthesis",
            message: "Closing parenthesis has no opening pair",
            position: lexeme.position,
          });
          depth = 0;
        }
        break;
      case LexemeKind.AND:
      case LexemeKind.OR:
        break;
      case LexemeKind.NOT:
        pendingNegated = !pendingNegated;
        pendingNegationPosition = lexeme.position;
        break;
      case LexemeKind.PHRASE: {
        const terms = analyzeTerms(lexeme.text);
        if (terms.length === 0) break;
        clauses.push({
          kind: ClauseKind.PHRASE,
          text: lexeme.text.trim(),
          field: pendingField,
          negated: pendingNegated,
          position: lexeme.position,
        });
        reset();
        break;
      }
      case LexemeKind.WORD: {
        let word = lexeme.text;
        const colon = word.indexOf(":");
        if (colon >= 0) {
          const field = word.slice(0, colon);
          word = word.slice(colon + 1);
          if (!field) {
            issues.push({
              code: "empty_field",
              message: "Field scope cannot be blank",
              position: lexeme.position,
            });
          } else {
            pendingField = normalizeField(field);
            pendingFieldPosition = lexeme.position;
          }
          if (!word) break;
        }
        if (!word) break;
        if (
          analyzeTerms(word.replace(/\*$/, "")).length === 0 &&
          !word.endsWith("*")
        ) {
          reset();
          break;
        }
        const prefix = word.endsWith("*");
        clauses.push({
          kind: prefix ? ClauseKind.PREFIX : ClauseKind.TERM,
          text: prefix ? prefixOf(word.slice(0, -1)) : word,
          field: pendingField,
          negated: pendingNegated,
          position: lexeme.position,
        });
        reset();
        break;
      }
    }
  }
  if (pendingField !== null) {
    issues.push({
      code: "dangling_field",
      message: `Field scope ${pendingField}: has no value`,
      position: pendingFieldPosition,
    });
  }
  if (pendingNegated) {
    issues.push({
      code: "dangling_not",
      message: "Negation has no value",
      position: pendingNegationPosition,
    });
  }
  if (depth !== 0) {
    issues.push({
      code: "unbalanced_parenthesis",
      message: "Opening parenthesis is never closed",
      position: text.length,
    });
  }
  return { clauses, issues, depth };
}

export function serializeClause(clause: QueryClause): string {
  const field = clause.field ? `${clause.field}:` : "";
  const negation = clause.negated ? "-" : "";
  const text =
    clause.kind === ClauseKind.PHRASE
      ? `"${clause.text}"`
      : clause.kind === ClauseKind.PREFIX
        ? `${clause.text}*`
        : clause.text;
  return `${negation}${field}${text}`;
}

export function serializeClauses(clauses: readonly QueryClause[]): string {
  return clauses.map(serializeClause).join(" ");
}

export function withNegated(
  clauses: readonly QueryClause[],
  index: number,
): readonly QueryClause[] {
  return clauses.map((clause, position) =>
    position === index ? { ...clause, negated: !clause.negated } : clause,
  );
}

export function withField(
  clauses: readonly QueryClause[],
  index: number,
  field: string | null,
): readonly QueryClause[] {
  const normalized = field === null ? null : normalizeField(field);
  return clauses.map((clause, position) =>
    position === index ? { ...clause, field: normalized } : clause,
  );
}

export function withoutClause(
  clauses: readonly QueryClause[],
  index: number,
): readonly QueryClause[] {
  return clauses.filter((_clause, position) => position !== index);
}

export function querySummary(text: string): QuerySummary {
  const { clauses } = parseQueryDraft(text);
  const terms: string[] = [];
  const phrases: string[] = [];
  const prefixes: string[] = [];
  const fields: string[] = [];
  let negated = 0;
  for (const clause of clauses) {
    if (clause.negated) negated += 1;
    if (clause.field && !fields.includes(clause.field))
      fields.push(clause.field);
    if (clause.kind === ClauseKind.PHRASE) phrases.push(clause.text);
    else if (clause.kind === ClauseKind.PREFIX) prefixes.push(clause.text);
    else terms.push(clause.text);
  }
  return {
    terms,
    phrases,
    prefixes,
    fields,
    negated,
    clauseCount: clauses.length,
  };
}

export function draftIssuesToMessages(draft: QueryDraft): readonly string[] {
  return draft.issues.map((issue) => issue.message);
}
