/**
 * Client-side secret scanning.
 *
 * The detectors mirror the Python `scanning.py` rule families so the UI can
 * highlight what the backend would report while a note is edited. Findings
 * carry spans and masked previews only: the matched secret is never copied
 * into the finding object.
 */

import {
  Confidence,
  MAX_FINDINGS,
  SecretKind,
  confidenceRank,
  highestConfidence,
  maskSecret,
  type ScanFindingWire,
  type ScanSummaryWire,
} from "./types";

export interface DetectionRule {
  id: string;
  kind: SecretKind;
  pattern: RegExp;
  confidence: Confidence;
  description: string;
  secretGroup: number;
  replacement: string;
}

export interface ScanOptions {
  includeEntropy?: boolean;
  limit?: number;
}

export const HIGH_ENTROPY_MIN_LENGTH = 24;

export const DEFAULT_DETECTION_RULES: readonly DetectionRule[] = [
  {
    id: "aws.access_key",
    kind: SecretKind.API_KEY,
    pattern: /\b((?:AKIA|ASIA)[0-9A-Z]{16})\b/g,
    confidence: Confidence.HIGH,
    description: "AWS access key identifier",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "aws.secret_key",
    kind: SecretKind.API_KEY,
    pattern: /aws_?secret_?access_?key\s*[=:]\s*["']?([A-Za-z0-9/+=]{40})/gi,
    confidence: Confidence.HIGH,
    description: "AWS secret access key assignment",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "github.token",
    kind: SecretKind.TOKEN,
    pattern: /\b(gh[pousr]_[A-Za-z0-9]{36,255})\b/g,
    confidence: Confidence.HIGH,
    description: "GitHub personal access or app token",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "slack.token",
    kind: SecretKind.TOKEN,
    pattern: /\b(xox[abprs]-[A-Za-z0-9-]{10,250})\b/g,
    confidence: Confidence.HIGH,
    description: "Slack bot, user or app token",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "stripe.secret_key",
    kind: SecretKind.API_KEY,
    pattern: /\b(sk_(?:live|test)_[A-Za-z0-9]{16,247})\b/g,
    confidence: Confidence.HIGH,
    description: "Stripe secret API key",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "private_key.block",
    kind: SecretKind.PRIVATE_KEY,
    pattern: /-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----/g,
    confidence: Confidence.HIGH,
    description: "PEM private key header",
    secretGroup: 0,
    replacement: "[redacted]",
  },
  {
    id: "jwt.compact",
    kind: SecretKind.JWT,
    pattern:
      /\b(eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,})/g,
    confidence: Confidence.HIGH,
    description: "Compact JSON Web Token",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "password.assignment",
    kind: SecretKind.PASSWORD,
    pattern: /(?:password|passwd|pwd)\s*[=:]\s*["']?([^\s"'<>]{8,128})/gi,
    confidence: Confidence.MEDIUM,
    description: "Password assignment with a literal value",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "generic.api_key",
    kind: SecretKind.API_KEY,
    pattern:
      /(?:api[_-]?key|apikey|access[_-]?token)\s*[=:]\s*["']?([A-Za-z0-9_-]{16,128})/gi,
    confidence: Confidence.MEDIUM,
    description: "Generic API key assignment",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "bearer.token",
    kind: SecretKind.TOKEN,
    pattern: /\bbearer\s+([A-Za-z0-9._~+/=-]{12,512})/gi,
    confidence: Confidence.MEDIUM,
    description: "Authorization bearer token",
    secretGroup: 1,
    replacement: "[redacted]",
  },
  {
    id: "recovery.code",
    kind: SecretKind.RECOVERY_CODE,
    pattern: /\b([A-Z2-9]{4}(?:-[A-Z2-9]{4}){3})\b/g,
    confidence: Confidence.LOW,
    description: "Grouped single-use recovery code",
    secretGroup: 1,
    replacement: "[redacted]",
  },
];

export function shannonEntropy(text: string): number {
  if (text.length === 0) return 0;
  const counts = new Map<string, number>();
  for (const char of text) {
    counts.set(char, (counts.get(char) ?? 0) + 1);
  }
  let entropy = 0;
  for (const count of counts.values()) {
    const probability = count / text.length;
    entropy -= probability * Math.log2(probability);
  }
  return entropy;
}

export function looksHighEntropy(text: string): boolean {
  if (text.length < HIGH_ENTROPY_MIN_LENGTH || text.length > 512) return false;
  const classes = [
    /[a-z]/.test(text),
    /[A-Z]/.test(text),
    /[0-9]/.test(text),
    /[^A-Za-z0-9]/.test(text),
  ].filter(Boolean).length;
  return classes >= 3 && shannonEntropy(text) >= 3.5;
}

export function highEntropyCandidates(
  text: string,
  minimum = HIGH_ENTROPY_MIN_LENGTH,
): Array<{ start: number; end: number }> {
  const spans: Array<{ start: number; end: number }> = [];
  const pattern = new RegExp(`[A-Za-z0-9_+/=-]{${minimum},512}`, "g");
  for (const match of text.matchAll(pattern)) {
    if (match.index === undefined) continue;
    if (looksHighEntropy(match[0])) {
      spans.push({ start: match.index, end: match.index + match[0].length });
    }
  }
  return spans;
}

export function lineOf(text: string, offset: number): number {
  if (offset < 0 || offset > text.length) {
    throw new Error("Offset is outside the text");
  }
  let line = 1;
  for (let index = 0; index < offset; index += 1) {
    if (text[index] === "\n") line += 1;
  }
  return line;
}

function matchSpans(
  text: string,
  rule: DetectionRule,
): Array<{ start: number; end: number }> {
  const spans: Array<{ start: number; end: number }> = [];
  const pattern = new RegExp(rule.pattern.source, rule.pattern.flags);
  for (const match of text.matchAll(pattern)) {
    if (match.index === undefined) continue;
    const group = match[rule.secretGroup];
    let start = match.index;
    let end = match.index + match[0].length;
    if (rule.secretGroup > 0 && group !== undefined) {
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

export function scanText(
  text: string,
  rules: readonly DetectionRule[] = DEFAULT_DETECTION_RULES,
  options: ScanOptions = {},
): ScanFindingWire[] {
  if (typeof text !== "string") {
    throw new Error("Scan input must be text");
  }
  const limit = options.limit ?? MAX_FINDINGS;
  if (!Number.isInteger(limit) || limit < 1) {
    throw new Error("Finding limit must be a positive integer");
  }
  const candidates: ScanFindingWire[] = [];
  for (const rule of rules) {
    for (const span of matchSpans(text, rule)) {
      candidates.push({
        rule_id: rule.id,
        kind: rule.kind,
        confidence: rule.confidence,
        start: span.start,
        end: span.end,
        line: lineOf(text, span.start),
        preview: maskSecret(text.slice(span.start, span.end)),
      });
    }
  }
  if (options.includeEntropy ?? true) {
    highEntropyCandidates(text).forEach((span, index) => {
      candidates.push({
        rule_id: `entropy.run.${index + 1}`,
        kind: SecretKind.HIGH_ENTROPY,
        confidence: Confidence.LOW,
        start: span.start,
        end: span.end,
        line: lineOf(text, span.start),
        preview: maskSecret(text.slice(span.start, span.end)),
      });
    });
  }
  const ordered = [...candidates].sort((left, right) => {
    const confidence =
      confidenceRank(right.confidence) - confidenceRank(left.confidence);
    if (confidence !== 0) return confidence;
    const length = right.end - right.start - (left.end - left.start);
    if (length !== 0) return length;
    return left.rule_id.localeCompare(right.rule_id);
  });
  const accepted: ScanFindingWire[] = [];
  for (const candidate of ordered) {
    const overlaps = accepted.some(
      (existing) =>
        candidate.start < existing.end && existing.start < candidate.end,
    );
    if (overlaps) continue;
    accepted.push(candidate);
    if (accepted.length >= limit) break;
  }
  return accepted.sort(
    (left, right) =>
      left.start - right.start ||
      left.end - right.end ||
      left.rule_id.localeCompare(right.rule_id),
  );
}

export function summarizeFindings(
  findings: readonly ScanFindingWire[],
): ScanSummaryWire {
  const byKind: Record<string, number> = {};
  const byConfidence: Record<string, number> = {};
  for (const finding of findings) {
    byKind[finding.kind] = (byKind[finding.kind] ?? 0) + 1;
    byConfidence[finding.confidence] =
      (byConfidence[finding.confidence] ?? 0) + 1;
  }
  return {
    total: findings.length,
    by_kind: Object.fromEntries(
      Object.entries(byKind).sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    ),
    by_confidence: Object.fromEntries(
      Object.entries(byConfidence).sort(([left], [right]) =>
        left.localeCompare(right),
      ),
    ),
    highest: highestConfidence(findings.map((finding) => finding.confidence)),
  };
}

export function containsSecret(
  text: string,
  rules: readonly DetectionRule[] = DEFAULT_DETECTION_RULES,
): boolean {
  return scanText(text, rules, { includeEntropy: false }).some(
    (finding) =>
      confidenceRank(finding.confidence) >= confidenceRank(Confidence.MEDIUM),
  );
}

export function redactPreview(
  text: string,
  findings: readonly ScanFindingWire[],
  limit = 120,
): string {
  const spans = [...findings].sort((left, right) => left.start - right.start);
  const pieces: string[] = [];
  let cursor = 0;
  for (const finding of spans) {
    if (finding.start < cursor) continue;
    pieces.push(text.slice(cursor, finding.start), "[redacted]");
    cursor = finding.end;
  }
  pieces.push(text.slice(cursor));
  const rendered = pieces.join("").replace(/\n/g, " ");
  return rendered.length <= limit
    ? rendered
    : `${rendered.slice(0, Math.max(0, limit - 1))}…`;
}

export function findingsByKind(
  findings: readonly ScanFindingWire[],
  kind: SecretKind,
): ScanFindingWire[] {
  return findings.filter((finding) => finding.kind === kind);
}

export function ruleIds(rules: readonly DetectionRule[]): string[] {
  return rules
    .map((rule) => rule.id)
    .sort((left, right) => left.localeCompare(right));
}

export function validateRules(rules: readonly DetectionRule[]): string[] {
  const problems: string[] = [];
  const seen = new Set<string>();
  for (const rule of rules) {
    if (seen.has(rule.id)) problems.push(`duplicate rule id: ${rule.id}`);
    seen.add(rule.id);
    if (!(rule.pattern instanceof RegExp)) {
      problems.push(`rule ${rule.id} has no regular expression`);
    }
  }
  return problems.sort((left, right) => left.localeCompare(right));
}
