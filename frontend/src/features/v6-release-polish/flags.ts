import {
  FLAG_REASONS,
  FlagReason,
  MAX_FLAGS,
  MAX_MESSAGE_LENGTH,
  MAX_SUBJECT_LENGTH,
  flagReasonExplanation,
  fnv1a32,
  requireInt,
  requireText,
  type ValidationIssue,
  validationIssue,
} from "./types";

export const BUCKET_COUNT = 100;

export interface FlagDefinition {
  key: string;
  description: string;
  defaultEnabled: boolean;
  rollout: number;
  allowlist: readonly string[];
  denylist: readonly string[];
  owner: string;
  archived: boolean;
}

export interface FlagEvaluation {
  key: string;
  subject: string;
  enabled: boolean;
  reason: FlagReason;
  bucket: number;
}

export interface FlagSet {
  definitions: readonly FlagDefinition[];
}

export class FlagError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "FlagError";
    this.code = code;
  }
}

export function requireFlagKey(value: unknown): string {
  const key = requireText(value, "flag key", 96).toLowerCase();
  if (!/^[a-z]/.test(key)) {
    throw new Error(`Flag key must start with a letter: ${key}`);
  }
  if (!/^[a-z0-9._-]+$/.test(key)) {
    throw new Error(`Flag key contains unsupported characters: ${key}`);
  }
  if (key.includes("..") || key.endsWith(".")) {
    throw new Error(`Flag key has empty segments: ${key}`);
  }
  return key;
}

export function requireSubject(value: unknown): string {
  return requireText(value, "flag subject", MAX_SUBJECT_LENGTH);
}

export function rolloutBucket(flagKey: string, subject: string): number {
  const key = requireFlagKey(flagKey);
  const who = requireSubject(subject);
  return fnv1a32(`${key}:${who}`) % BUCKET_COUNT;
}

export function makeFlagDefinition(input: {
  key: string;
  description?: string;
  defaultEnabled?: boolean;
  rollout?: number;
  allowlist?: readonly string[];
  denylist?: readonly string[];
  owner?: string;
  archived?: boolean;
}): FlagDefinition {
  const allowlist = [
    ...new Set((input.allowlist ?? []).map(requireSubject)),
  ].sort();
  const denylist = [
    ...new Set((input.denylist ?? []).map(requireSubject)),
  ].sort();
  const overlap = allowlist.filter((subject) => denylist.includes(subject));
  if (overlap.length > 0) {
    throw new Error(
      `Subjects cannot be both allowed and denied: ${overlap.join(", ")}`,
    );
  }
  return {
    key: requireFlagKey(input.key),
    description:
      input.description === undefined || input.description.length === 0
        ? ""
        : requireText(
            input.description,
            "flag description",
            MAX_MESSAGE_LENGTH,
          ),
    defaultEnabled: input.defaultEnabled ?? false,
    rollout: requireInt(input.rollout ?? 0, "flag rollout", 0, BUCKET_COUNT),
    allowlist,
    denylist,
    owner:
      input.owner === undefined || input.owner.length === 0
        ? ""
        : requireSubject(input.owner),
    archived: input.archived ?? false,
  };
}

export function flagFromWire(raw: Record<string, unknown>): FlagDefinition {
  const subjects = (value: unknown): string[] =>
    Array.isArray(value) ? value.map((item) => String(item)) : [];
  return makeFlagDefinition({
    key: String(raw.key ?? ""),
    description: String(raw.description ?? ""),
    defaultEnabled: Boolean(raw.default_enabled ?? false),
    rollout: Number(raw.rollout ?? 0),
    allowlist: subjects(raw.allowlist),
    denylist: subjects(raw.denylist),
    owner: String(raw.owner ?? ""),
    archived: Boolean(raw.archived ?? false),
  });
}

export function flagToWire(
  definition: FlagDefinition,
): Record<string, unknown> {
  return {
    key: definition.key,
    description: definition.description,
    default_enabled: definition.defaultEnabled,
    rollout: definition.rollout,
    allowlist: [...definition.allowlist],
    denylist: [...definition.denylist],
    owner: definition.owner,
    archived: definition.archived,
  };
}

export function rolloutRatio(definition: FlagDefinition): number {
  return definition.rollout / BUCKET_COUNT;
}

export function isFullyRolledOut(definition: FlagDefinition): boolean {
  return definition.rollout >= BUCKET_COUNT;
}

export function withRollout(
  definition: FlagDefinition,
  rollout: number,
): FlagDefinition {
  return { ...definition, rollout };
}

export function withDefault(
  definition: FlagDefinition,
  enabled: boolean,
): FlagDefinition {
  return { ...definition, defaultEnabled: enabled };
}

export function allowSubject(
  definition: FlagDefinition,
  subject: string,
): FlagDefinition {
  const who = requireSubject(subject);
  return {
    ...definition,
    allowlist: [...new Set([...definition.allowlist, who])].sort(),
    denylist: definition.denylist.filter((item) => item !== who),
  };
}

export function denySubject(
  definition: FlagDefinition,
  subject: string,
): FlagDefinition {
  const who = requireSubject(subject);
  return {
    ...definition,
    denylist: [...new Set([...definition.denylist, who])].sort(),
    allowlist: definition.allowlist.filter((item) => item !== who),
  };
}

export function archiveFlag(definition: FlagDefinition): FlagDefinition {
  return { ...definition, archived: true };
}

export function evaluateFlag(
  definition: FlagDefinition,
  subject: string,
): FlagEvaluation {
  const who = requireSubject(subject);
  const bucket = rolloutBucket(definition.key, who);
  const result = (enabled: boolean, reason: FlagReason): FlagEvaluation => ({
    key: definition.key,
    subject: who,
    enabled,
    reason,
    bucket,
  });
  if (definition.archived) return result(false, FlagReason.DISABLED);
  if (definition.denylist.includes(who))
    return result(false, FlagReason.DENYLIST);
  if (definition.allowlist.includes(who))
    return result(true, FlagReason.ALLOWLIST);
  if (definition.rollout <= 0)
    return result(definition.defaultEnabled, FlagReason.DEFAULT);
  if (isFullyRolledOut(definition))
    return result(true, FlagReason.ROLLOUT_FULL);
  if (bucket < definition.rollout)
    return result(true, FlagReason.ROLLOUT_INCLUDED);
  return result(false, FlagReason.ROLLOUT_EXCLUDED);
}

export function flagExplanation(evaluation: FlagEvaluation): string {
  return flagReasonExplanation(evaluation.reason);
}

export function makeFlagSet(
  definitions: readonly FlagDefinition[] = [],
): FlagSet {
  if (definitions.length > MAX_FLAGS) {
    throw new Error(`A flag set supports at most ${MAX_FLAGS} flags`);
  }
  const keys = definitions.map((definition) => definition.key);
  if (new Set(keys).size !== keys.length) {
    throw new Error("Flag keys must be unique");
  }
  return {
    definitions: [...definitions].sort((left, right) =>
      left.key.localeCompare(right.key),
    ),
  };
}

export function flagSetKeys(flags: FlagSet): string[] {
  return flags.definitions.map((definition) => definition.key);
}

export function getFlag(flags: FlagSet, key: string): FlagDefinition | null {
  const normalized = key.trim().toLowerCase();
  return flags.definitions.find((item) => item.key === normalized) ?? null;
}

export function requireFlag(flags: FlagSet, key: string): FlagDefinition {
  const definition = getFlag(flags, key);
  if (definition === null) {
    throw new FlagError("flags.unknown_flag", `Unknown feature flag: ${key}`);
  }
  return definition;
}

export function evaluateInSet(
  flags: FlagSet,
  key: string,
  subject: string,
): FlagEvaluation {
  return evaluateFlag(requireFlag(flags, key), subject);
}

export function evaluateAll(flags: FlagSet, subject: string): FlagEvaluation[] {
  return flags.definitions.map((definition) =>
    evaluateFlag(definition, subject),
  );
}

export function enabledKeys(flags: FlagSet, subject: string): string[] {
  return evaluateAll(flags, subject)
    .filter((evaluation) => evaluation.enabled)
    .map((evaluation) => evaluation.key);
}

export function withFlag(flags: FlagSet, definition: FlagDefinition): FlagSet {
  const existing = flags.definitions.filter(
    (item) => item.key !== definition.key,
  );
  return makeFlagSet([...existing, definition]);
}

export function withoutFlag(flags: FlagSet, key: string): FlagSet {
  const normalized = key.trim().toLowerCase();
  const remaining = flags.definitions.filter((item) => item.key !== normalized);
  if (remaining.length === flags.definitions.length) {
    throw new FlagError("flags.unknown_flag", `Unknown feature flag: ${key}`);
  }
  return makeFlagSet(remaining);
}

export function validateFlagSet(flags: FlagSet): ValidationIssue[] {
  const issues: ValidationIssue[] = [];
  if (flags.definitions.length === 0) {
    issues.push(
      validationIssue(
        "release.flags.empty_set",
        "The flag set has no definitions",
        "flags",
      ),
    );
  }
  for (const definition of flags.definitions) {
    if (definition.archived && definition.rollout > 0) {
      issues.push(
        validationIssue(
          "release.flags.archived_rollout",
          "Archived flags should not keep a rollout percentage",
          definition.key,
        ),
      );
    }
  }
  return issues;
}

export function bucketDistribution(
  flagKey: string,
  subjects: readonly string[],
): Record<number, number> {
  const counts: Record<number, number> = {};
  for (const subject of subjects) {
    const bucket = rolloutBucket(flagKey, subject);
    counts[bucket] = (counts[bucket] ?? 0) + 1;
  }
  return Object.fromEntries(
    Object.entries(counts)
      .map(([bucket, count]) => [Number(bucket), count] as const)
      .sort(([left], [right]) => left - right),
  );
}

export function rolloutShare(
  flagKey: string,
  subjects: readonly string[],
  rollout: number,
): number {
  if (subjects.length === 0) return 0;
  const covered = subjects.filter(
    (subject) => rolloutBucket(flagKey, subject) < rollout,
  ).length;
  return covered / subjects.length;
}

export function changedFlagKeys(before: FlagSet, after: FlagSet): string[] {
  const keys = new Set([...flagSetKeys(before), ...flagSetKeys(after)]);
  return [...keys]
    .sort()
    .filter(
      (key) =>
        JSON.stringify(getFlag(before, key)) !==
        JSON.stringify(getFlag(after, key)),
    );
}

export function evaluationRow(
  evaluation: FlagEvaluation,
): [string, string, string] {
  return [evaluation.key, evaluation.enabled ? "on" : "off", evaluation.reason];
}

export const DEFAULT_FLAGS: readonly FlagDefinition[] = [
  makeFlagDefinition({
    key: "release.polish",
    description: "Show the release polish workspace.",
    defaultEnabled: true,
    rollout: 100,
    owner: "core-team",
  }),
  makeFlagDefinition({
    key: "release.tour",
    description: "Offer the onboarding tour on first run.",
    rollout: 50,
    owner: "ux-team",
  }),
  makeFlagDefinition({
    key: "release.skeletons",
    description: "Render skeleton placeholders while data loads.",
    defaultEnabled: true,
    rollout: 25,
    owner: "ux-team",
  }),
  makeFlagDefinition({
    key: "release.experimental",
    description: "Opt-in experimental release features.",
    rollout: 0,
    allowlist: ["dogfood"],
    owner: "core-team",
  }),
];

export function defaultFlagSet(): FlagSet {
  return makeFlagSet(DEFAULT_FLAGS);
}

export function reasonValues(): readonly FlagReason[] {
  return FLAG_REASONS;
}
