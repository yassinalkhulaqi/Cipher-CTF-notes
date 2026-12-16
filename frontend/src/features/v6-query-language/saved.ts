/**
 * Pure helpers for the saved-search chip collection.
 *
 * Identifiers are monotonic integers that are never reused, names are unique
 * case-insensitively, and ordering is deterministic: pinned first, then name,
 * then id.
 */

import { tryParse } from "./parse";
import {
  MAX_NAME_LENGTH,
  MAX_QUERY_LENGTH,
  type SavedSearch,
  type ValidationIssue,
} from "./types";

/** Raised for invalid saved-search collection operations. */
export class SavedSearchError extends Error {
  readonly issues: readonly ValidationIssue[];

  constructor(message: string, issues: readonly ValidationIssue[] = []) {
    super(message);
    this.name = "SavedSearchError";
    this.issues = issues;
  }
}

export interface SavedSearchInput {
  readonly name: string;
  readonly query: string;
  readonly pinned?: boolean;
}

function issue(
  code: string,
  message: string,
  path: string,
  position?: number,
): ValidationIssue {
  return position === undefined
    ? { code, message, path }
    : { code, message, path, position };
}

/** Trim a saved-search name. */
export function normalizeSavedName(name: string): string {
  return name.trim();
}

/** Validate a saved-search input, returning every structured issue. */
export function validateSavedSearch(
  input: SavedSearchInput,
): readonly ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  const name = normalizeSavedName(input.name);
  if (!name || name.length > MAX_NAME_LENGTH) {
    issues.push(
      issue(
        "invalid_name",
        `Name must be 1-${MAX_NAME_LENGTH} characters`,
        "name",
      ),
    );
  }
  const query = input.query.trim();
  if (!query) {
    issues.push(issue("invalid_query", "Query cannot be blank", "query", 0));
  } else if (query.length > MAX_QUERY_LENGTH) {
    issues.push(
      issue(
        "too_long",
        `Query exceeds ${MAX_QUERY_LENGTH} characters`,
        "query",
        0,
      ),
    );
  } else {
    const outcome = tryParse(query);
    if (!outcome.ok && outcome.error !== null) {
      issues.push(
        issue(
          outcome.error.code,
          outcome.error.message,
          "query",
          outcome.error.position,
        ),
      );
    }
  }
  if (input.pinned !== undefined && typeof input.pinned !== "boolean") {
    issues.push(issue("invalid_type", "Pinned must be a boolean", "pinned"));
  }
  return issues;
}

/** Return the next monotonic saved-search id. */
export function nextSavedId(searches: readonly SavedSearch[]): number {
  return (
    searches.reduce((highest, entry) => Math.max(highest, entry.id), 0) + 1
  );
}

/** Return searches ordered for display. */
export function sortSavedSearches(
  searches: readonly SavedSearch[],
  pinnedFirst = true,
): readonly SavedSearch[] {
  return [...searches].sort((left, right) => {
    if (pinnedFirst && left.pinned !== right.pinned)
      return left.pinned ? -1 : 1;
    const byName = left.name
      .toLowerCase()
      .localeCompare(right.name.toLowerCase());
    if (byName !== 0) return byName;
    return left.id - right.id;
  });
}

/** Find a saved search by case-insensitive name. */
export function findSavedByName(
  searches: readonly SavedSearch[],
  name: string,
): SavedSearch | null {
  const folded = normalizeSavedName(name).toLowerCase();
  return searches.find((entry) => entry.name.toLowerCase() === folded) ?? null;
}

/** Replace a saved search by id, or append it, keeping id order. */
export function upsertSavedSearch(
  searches: readonly SavedSearch[],
  saved: SavedSearch,
): readonly SavedSearch[] {
  const merged = searches
    .filter((entry) => entry.id !== saved.id)
    .concat(saved);
  return merged.sort((left, right) => left.id - right.id);
}

function assertUniqueName(
  searches: readonly SavedSearch[],
  name: string,
  excludeId?: number,
): void {
  const clash = searches.find(
    (entry) =>
      entry.id !== excludeId && entry.name.toLowerCase() === name.toLowerCase(),
  );
  if (clash !== undefined) {
    throw new SavedSearchError(`Saved search name already exists: ${name}`);
  }
}

/** Validate and append a saved search with a fresh id. */
export function addSavedSearch(
  searches: readonly SavedSearch[],
  input: SavedSearchInput,
): readonly SavedSearch[] {
  const issues = validateSavedSearch(input);
  if (issues.length > 0) {
    throw new SavedSearchError(issues[0].message, issues);
  }
  const name = normalizeSavedName(input.name);
  assertUniqueName(searches, name);
  const saved: SavedSearch = {
    id: nextSavedId(searches),
    name,
    query: input.query.trim(),
    pinned: input.pinned ?? false,
  };
  return upsertSavedSearch(searches, saved);
}

/** Validate and patch one saved search. */
export function updateSavedSearch(
  searches: readonly SavedSearch[],
  id: number,
  patch: Partial<SavedSearchInput>,
): readonly SavedSearch[] {
  const current = searches.find((entry) => entry.id === id);
  if (current === undefined)
    throw new SavedSearchError(`Unknown saved search: ${id}`);
  const candidate: SavedSearchInput = {
    name: patch.name ?? current.name,
    query: patch.query ?? current.query,
    pinned: patch.pinned ?? current.pinned,
  };
  const issues = validateSavedSearch(candidate);
  if (issues.length > 0) {
    throw new SavedSearchError(issues[0].message, issues);
  }
  const name = normalizeSavedName(candidate.name);
  assertUniqueName(searches, name, id);
  return upsertSavedSearch(searches, {
    id,
    name,
    query: candidate.query.trim(),
    pinned: candidate.pinned ?? false,
  });
}

/** Delete a saved search, returning the remaining collection. */
export function deleteSavedSearch(
  searches: readonly SavedSearch[],
  id: number,
): readonly SavedSearch[] {
  return searches.filter((entry) => entry.id !== id);
}

/** Toggle or set the pinned flag of one saved search. */
export function pinSavedSearch(
  searches: readonly SavedSearch[],
  id: number,
  pinned?: boolean,
): readonly SavedSearch[] {
  const current = searches.find((entry) => entry.id === id);
  if (current === undefined)
    throw new SavedSearchError(`Unknown saved search: ${id}`);
  return upsertSavedSearch(searches, {
    ...current,
    pinned: pinned ?? !current.pinned,
  });
}
