import type { RedactionHit, SecretRule } from "./types";

interface RuleSpec {
  readonly name: string;
  readonly source: string;
  readonly flags: string;
  readonly replacement: string;
}

const RULE_SPECS: readonly RuleSpec[] = [
  {
    name: "aws_access_key",
    source: "\\bAKIA[0-9A-Z]{16}\\b",
    flags: "g",
    replacement: "[redacted]",
  },
  {
    name: "bearer_token",
    source: "\\bbearer\\s+[A-Za-z0-9._~+/=-]{8,}",
    flags: "gi",
    replacement: "[redacted]",
  },
  {
    name: "jwt",
    source:
      "\\beyJ[A-Za-z0-9_-]{8,}\\.[A-Za-z0-9_-]{8,}\\.[A-Za-z0-9_-]{8,}\\b",
    flags: "g",
    replacement: "[redacted]",
  },
  {
    name: "private_key",
    source: "-----BEGIN [A-Z ]*PRIVATE KEY-----",
    flags: "g",
    replacement: "-----BEGIN [redacted]-----",
  },
  {
    name: "assigned_secret",
    source:
      "(api[_-]?key|token|secret|password)\\b\\s*[:=]\\s*[\"']?[A-Za-z0-9._/+-]{8,}",
    flags: "gi",
    replacement: "$1=[redacted]",
  },
  {
    name: "long_hex_secret",
    source: "\\b[0-9a-fA-F]{32,}\\b",
    flags: "g",
    replacement: "[redacted]",
  },
];

export const DEFAULT_SECRET_RULES: readonly SecretRule[] = RULE_SPECS.map(
  (spec) => ({
    name: spec.name,
    pattern: new RegExp(spec.source, spec.flags.replace("g", "")),
    replacement: spec.replacement,
  }),
);

function globalPattern(rule: SecretRule): RegExp {
  const flags = rule.pattern.flags.includes("g")
    ? rule.pattern.flags
    : `${rule.pattern.flags}g`;
  return new RegExp(rule.pattern.source, flags);
}

export function findSecrets(
  text: string,
  rules: readonly SecretRule[] = DEFAULT_SECRET_RULES,
): readonly RedactionHit[] {
  const hits: RedactionHit[] = [];
  for (const rule of rules) {
    const pattern = globalPattern(rule);
    for (const match of text.matchAll(pattern)) {
      const start = match.index ?? 0;
      const end = start + match[0].length;
      hits.push({
        rule: rule.name,
        start,
        end,
        preview:
          match[0].length <= 48 ? match[0] : `${match[0].slice(0, 45)}...`,
      });
    }
  }
  return hits.sort(
    (left, right) =>
      left.start - right.start ||
      left.end - right.end ||
      left.rule.localeCompare(right.rule),
  );
}

export function redactText(
  text: string,
  rules: readonly SecretRule[] = DEFAULT_SECRET_RULES,
): string {
  let result = text;
  for (const rule of rules) {
    result = result.replace(globalPattern(rule), rule.replacement);
  }
  return result;
}

export function redactPreview(
  text: string,
  rules: readonly SecretRule[] = DEFAULT_SECRET_RULES,
  limit = 4096,
): string {
  const bounded = text.slice(0, Math.max(1, limit));
  const redacted = redactText(bounded, rules);
  return text.length > bounded.length ? `${redacted}...` : redacted;
}

export function maskValue(value: string): string {
  if (value.length <= 4) return "*".repeat(value.length);
  return `${value.slice(0, 2)}${"*".repeat(Math.max(1, value.length - 4))}${value.slice(-2)}`;
}

export function hasSecrets(
  text: string,
  rules: readonly SecretRule[] = DEFAULT_SECRET_RULES,
): boolean {
  return findSecrets(text, rules).length > 0;
}
