/**
 * Client-side redaction with span reporting.
 *
 * Rules are applied leftmost-first with declaration order as the tie-breaker,
 * and every replacement is reported as a span so the UI can underline exactly
 * what was hidden. The engine never returns the matched text, only offsets and
 * the replacement token.
 */

import type { RedactionResultWire, RedactionSpanWire } from "./types";

export interface RedactionRule {
  id: string;
  pattern: RegExp;
  replacement: string;
  group: number;
  description: string;
}

export const DEFAULT_REDACTION_RULES: readonly RedactionRule[] = [
  {
    id: "assignment.secret",
    pattern:
      /(?:password|passwd|pwd|secret|token)\s*[=:]\s*["']?([^\s"'<>]{6,128})/gi,
    replacement: "[redacted]",
    group: 1,
    description: "Credential assignment values",
  },
  {
    id: "bearer.header",
    pattern: /\bbearer\s+([A-Za-z0-9._~+/=-]{12,512})/gi,
    replacement: "[redacted]",
    group: 1,
    description: "Bearer tokens in headers",
  },
  {
    id: "aws.key",
    pattern: /\b((?:AKIA|ASIA)[0-9A-Z]{16})\b/g,
    replacement: "[redacted]",
    group: 1,
    description: "AWS access key identifiers",
  },
  {
    id: "jwt.token",
    pattern:
      /\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})/g,
    replacement: "[redacted]",
    group: 1,
    description: "Compact JWTs",
  },
  {
    id: "pem.key",
    pattern: /(-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----)/g,
    replacement: "[redacted]",
    group: 1,
    description: "PEM private key headers",
  },
  {
    id: "recovery.code",
    pattern: /\b([A-Z2-9]{4}(?:-[A-Z2-9]{4}){3})\b/g,
    replacement: "[redacted]",
    group: 1,
    description: "Grouped recovery codes",
  },
];

interface Candidate {
  start: number;
  end: number;
  order: number;
  rule: RedactionRule;
}

export function ruleSpans(
  text: string,
  rule: RedactionRule,
): Array<{ start: number; end: number }> {
  const spans: Array<{ start: number; end: number }> = [];
  const pattern = new RegExp(rule.pattern.source, rule.pattern.flags);
  for (const match of text.matchAll(pattern)) {
    if (match.index === undefined) continue;
    const group = match[rule.group];
    let start = match.index;
    let end = match.index + match[0].length;
    if (rule.group > 0 && group !== undefined) {
      const relative = match[0].indexOf(group);
      if (relative >= 0) {
        start = match.index + relative;
        end = start + group.length;
      }
    }
    if (end > start) spans.push({ start, end });
  }
  return spans;
}

export function redactText(
  text: string,
  rules: readonly RedactionRule[] = DEFAULT_REDACTION_RULES,
): RedactionResultWire {
  if (typeof text !== "string") {
    throw new Error("Redaction input must be text");
  }
  const candidates: Candidate[] = [];
  rules.forEach((rule, order) => {
    for (const span of ruleSpans(text, rule)) {
      candidates.push({ ...span, order, rule });
    }
  });
  candidates.sort(
    (left, right) =>
      left.start - right.start ||
      left.order - right.order ||
      right.end - right.start - (left.end - left.start),
  );
  const accepted: Candidate[] = [];
  let cursor = 0;
  for (const candidate of candidates) {
    if (candidate.start < cursor) continue;
    accepted.push(candidate);
    cursor = candidate.end;
  }
  let output = "";
  let position = 0;
  const spans: RedactionSpanWire[] = [];
  const counts: Record<string, number> = {};
  for (const candidate of accepted) {
    output += text.slice(position, candidate.start);
    output += candidate.rule.replacement;
    spans.push({
      start: candidate.start,
      end: candidate.end,
      rule_id: candidate.rule.id,
      replacement: candidate.rule.replacement,
      original_length: candidate.end - candidate.start,
    });
    counts[candidate.rule.id] = (counts[candidate.rule.id] ?? 0) + 1;
    position = candidate.end;
  }
  output += text.slice(position);
  return {
    text: output,
    spans,
    counts: Object.fromEntries(
      Object.entries(counts).sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    ),
    replacements: spans.length,
  };
}

export function policyPreview(
  text: string,
  rules: readonly RedactionRule[] = DEFAULT_REDACTION_RULES,
  limit = 120,
): string {
  const rendered = (redactText(text, rules).text ?? "").replace(/\n/g, " ");
  return rendered.length <= limit
    ? rendered
    : `${rendered.slice(0, Math.max(0, limit - 1))}…`;
}

export function redactValue(
  value: unknown,
  rules: readonly RedactionRule[] = DEFAULT_REDACTION_RULES,
  depth = 0,
): unknown {
  if (depth > 12) return "[redacted]";
  if (typeof value === "string") return redactText(value, rules).text;
  if (Array.isArray(value)) {
    return value.map((entry) => redactValue(entry, rules, depth + 1));
  }
  if (typeof value === "object" && value !== null) {
    const result: Record<string, unknown> = {};
    for (const [key, entry] of Object.entries(value)) {
      result[key] = redactValue(entry, rules, depth + 1);
    }
    return result;
  }
  return value;
}

export function mergeRules(
  ...groups: ReadonlyArray<readonly RedactionRule[]>
): RedactionRule[] {
  const merged = new Map<string, RedactionRule>();
  for (const group of groups) {
    for (const rule of group) {
      if (!merged.has(rule.id)) merged.set(rule.id, rule);
    }
  }
  return [...merged.values()];
}

export function validateRedactionRules(
  rules: readonly RedactionRule[],
): string[] {
  const problems: string[] = [];
  const seen = new Set<string>();
  for (const rule of rules) {
    if (seen.has(rule.id))
      problems.push(`duplicate redaction rule id: ${rule.id}`);
    seen.add(rule.id);
    if (!rule.replacement) problems.push(`rule ${rule.id} has no replacement`);
    if (!(rule.pattern instanceof RegExp)) {
      problems.push(`rule ${rule.id} has no regular expression`);
    }
  }
  return problems.sort((left, right) => left.localeCompare(right));
}

export function spanSignature(result: RedactionResultWire): string {
  return JSON.stringify({
    text: result.text ?? "",
    spans: result.spans.map((span) => [
      span.start,
      span.end,
      span.rule_id,
      span.replacement,
    ]),
  });
}
