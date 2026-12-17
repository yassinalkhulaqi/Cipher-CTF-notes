/**
 * Deterministic fuzzy command search and ranking.
 *
 * Query tokens are scored against command ids, titles, keywords and acronyms;
 * scores are additive and boosted by priority and recency. Ties always break
 * by command id so rankings are stable.
 */

import {
  MatchKind,
  compareIds,
  type CommandDefinition,
  type SearchMatch,
} from "./types";

export const SCORE_EXACT_ID = 1000;
export const SCORE_ID_PREFIX = 860;
export const SCORE_TITLE_PREFIX = 820;
export const SCORE_ACRONYM = 760;
export const SCORE_KEYWORD_EXACT = 720;
export const SCORE_ID_SEGMENT = 660;
export const SCORE_TITLE_WORD = 620;
export const SCORE_TITLE_SUBSTRING = 540;
export const SCORE_ID_SUBSTRING = 480;
export const SCORE_KEYWORD_PREFIX = 420;
export const SCORE_KEYWORD_SUBSTRING = 360;
export const SCORE_SUBSEQUENCE = 200;
export const RECENCY_BONUS = 40;
export const PRIORITY_WEIGHT = 2;
export const MAX_RECENCY_BONUS = 240;

const WORD_SPLIT = /[^a-z0-9]+/;
const SEGMENT_SPLIT = /[._-]+/;

export function normalizeQuery(text: string): string {
  return text.trim().toLowerCase().split(/\s+/).filter(Boolean).join(" ");
}

export function queryTokens(text: string): string[] {
  const normalized = normalizeQuery(text);
  return normalized.length === 0 ? [] : normalized.split(" ");
}

export function acronym(text: string): string {
  return text
    .toLowerCase()
    .split(WORD_SPLIT)
    .filter((word) => word.length > 0)
    .map((word) => word[0])
    .join("");
}

export function idAcronym(commandId: string): string {
  return commandId
    .toLowerCase()
    .split(SEGMENT_SPLIT)
    .filter((segment) => segment.length > 0)
    .map((segment) => segment[0])
    .join("");
}

export function isSubsequence(needle: string, haystack: string): boolean {
  let cursor = 0;
  for (const char of haystack) {
    if (cursor < needle.length && char === needle[cursor]) {
      cursor += 1;
    }
  }
  return cursor === needle.length;
}

interface TokenScore {
  readonly score: number;
  readonly kinds: readonly MatchKind[];
}

function scoreToken(
  token: string,
  command: CommandDefinition,
): TokenScore | null {
  const commandId = command.id.toLowerCase();
  const title = command.title.toLowerCase();
  const titleWords = title.split(WORD_SPLIT).filter(Boolean);
  const keywords = command.keywords.map((keyword) => keyword.toLowerCase());
  if (commandId === token) {
    return { score: SCORE_EXACT_ID, kinds: [MatchKind.EXACT] };
  }
  if (commandId.startsWith(token)) {
    return { score: SCORE_ID_PREFIX, kinds: [MatchKind.PREFIX] };
  }
  if (title.startsWith(token)) {
    return { score: SCORE_TITLE_PREFIX, kinds: [MatchKind.PREFIX] };
  }
  if (token === acronym(command.title) || token === idAcronym(command.id)) {
    return { score: SCORE_ACRONYM, kinds: [MatchKind.ACRONYM] };
  }
  if (keywords.includes(token)) {
    return { score: SCORE_KEYWORD_EXACT, kinds: [MatchKind.KEYWORD] };
  }
  const segments = commandId.split(SEGMENT_SPLIT).filter(Boolean);
  if (segments.some((segment) => segment.startsWith(token))) {
    return { score: SCORE_ID_SEGMENT, kinds: [MatchKind.PREFIX] };
  }
  if (titleWords.some((word) => word.startsWith(token))) {
    return { score: SCORE_TITLE_WORD, kinds: [MatchKind.PREFIX] };
  }
  if (title.includes(token)) {
    return { score: SCORE_TITLE_SUBSTRING, kinds: [MatchKind.SUBSTRING] };
  }
  if (commandId.includes(token)) {
    return { score: SCORE_ID_SUBSTRING, kinds: [MatchKind.SUBSTRING] };
  }
  if (keywords.some((keyword) => keyword.startsWith(token))) {
    return { score: SCORE_KEYWORD_PREFIX, kinds: [MatchKind.KEYWORD] };
  }
  if (keywords.some((keyword) => keyword.includes(token))) {
    return { score: SCORE_KEYWORD_SUBSTRING, kinds: [MatchKind.KEYWORD] };
  }
  if (
    token.length >= 2 &&
    (isSubsequence(token, title) || isSubsequence(token, commandId))
  ) {
    return { score: SCORE_SUBSEQUENCE, kinds: [MatchKind.SUBSTRING] };
  }
  return null;
}

function mergeKinds(groups: readonly (readonly MatchKind[])[]): MatchKind[] {
  const merged: MatchKind[] = [];
  for (const group of groups) {
    for (const kind of group) {
      if (!merged.includes(kind)) merged.push(kind);
    }
  }
  return merged;
}

export interface ScoreOptions {
  readonly recency?: number;
}

export function scoreCommand(
  query: string,
  command: CommandDefinition,
  options: ScoreOptions = {},
): SearchMatch | null {
  const recency = options.recency ?? 0;
  const tokens = queryTokens(query);
  const bonus = Math.min(recency * RECENCY_BONUS, MAX_RECENCY_BONUS);
  if (tokens.length === 0) {
    return {
      commandId: command.id,
      title: command.title,
      score: command.priority * PRIORITY_WEIGHT + bonus,
      kinds: recency > 0 ? [MatchKind.RECENT] : [],
    };
  }
  let total = 0;
  const groups: (readonly MatchKind[])[] = [];
  for (const token of tokens) {
    const result = scoreToken(token, command);
    if (result === null) return null;
    total += result.score;
    groups.push(result.kinds);
  }
  return {
    commandId: command.id,
    title: command.title,
    score: total + command.priority * PRIORITY_WEIGHT + bonus,
    kinds: mergeKinds(groups),
  };
}

export interface RankOptions {
  readonly recency?: Readonly<Record<string, number>>;
  readonly limit?: number | null;
  readonly includeHidden?: boolean;
  readonly enabledOnly?: boolean;
}

export function rankCommands(
  query: string,
  commands: readonly CommandDefinition[],
  options: RankOptions = {},
): SearchMatch[] {
  const recency = options.recency ?? {};
  const includeHidden = options.includeHidden ?? false;
  const enabledOnly = options.enabledOnly ?? true;
  const matches: SearchMatch[] = [];
  for (const command of commands) {
    if (command.hidden && !includeHidden) continue;
    if (enabledOnly && !command.enabled) continue;
    const match = scoreCommand(query, command, {
      recency: recency[command.id] ?? 0,
    });
    if (match !== null) matches.push(match);
  }
  matches.sort((left, right) =>
    left.score === right.score
      ? compareIds(left.commandId, right.commandId)
      : right.score - left.score,
  );
  const limit = options.limit ?? null;
  if (limit === null) return matches;
  if (limit < 0) throw new Error("Limit cannot be negative");
  return matches.slice(0, limit);
}

export function bestMatch(
  query: string,
  commands: readonly CommandDefinition[],
): SearchMatch | null {
  const ranked = rankCommands(query, commands, { limit: 1 });
  return ranked.length === 0 ? null : ranked[0];
}

export interface HighlightSegment {
  readonly text: string;
  readonly match: boolean;
}

export function highlightSegments(
  text: string,
  query: string,
): HighlightSegment[] {
  const tokens = queryTokens(query)
    .filter((token) => token.length > 0)
    .sort((left, right) => right.length - left.length);
  if (tokens.length === 0 || text.length === 0) {
    return [{ text, match: false }];
  }
  const lowered = text.toLowerCase();
  const ranges: [number, number][] = [];
  for (const token of tokens) {
    let cursor = 0;
    while (cursor < lowered.length) {
      const found = lowered.indexOf(token, cursor);
      if (found < 0) break;
      ranges.push([found, found + token.length]);
      cursor = found + token.length;
    }
  }
  ranges.sort((left, right) => left[0] - right[0]);
  const merged: [number, number][] = [];
  for (const range of ranges) {
    const last = merged[merged.length - 1];
    if (last !== undefined && range[0] <= last[1]) {
      last[1] = Math.max(last[1], range[1]);
    } else {
      merged.push([...range]);
    }
  }
  const segments: HighlightSegment[] = [];
  let position = 0;
  for (const [start, end] of merged) {
    if (start > position) {
      segments.push({ text: text.slice(position, start), match: false });
    }
    segments.push({ text: text.slice(start, end), match: true });
    position = end;
  }
  if (position < text.length) {
    segments.push({ text: text.slice(position), match: false });
  }
  return segments;
}
