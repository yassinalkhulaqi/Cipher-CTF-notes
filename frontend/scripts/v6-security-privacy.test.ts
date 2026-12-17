import assert from "node:assert/strict";
import test from "node:test";

import {
  API_VERSION,
  AuditKind,
  Confidence,
  MASK_CHAR,
  PrivacyCapability,
  PrivacyMode,
  RECOVERY_LENGTH,
  SECRET_KINDS,
  SecretKind,
  Severity,
  allowsCapability,
  apiMetaFromWire,
  auditEntryLabel,
  auditLabel,
  canonicalJson,
  capabilitiesForMode,
  clampLimit,
  confidenceDominates,
  confidenceRank,
  describeFinding,
  firstIssue,
  formatBytes,
  formatIssue,
  groupRecoveryCode,
  highestConfidence,
  isApiEnvelope,
  isApiFailure,
  isAuditKind,
  isConfidence,
  isPrivacyCapability,
  isPrivacyMode,
  isRecoveryCode,
  isRecoveryStatus,
  isValidDigest,
  isValidId,
  issuesAt,
  jsonNormalize,
  makeApiFailure,
  makeApiMeta,
  maskSecret,
  modeDescription,
  modeLabel,
  modeRestricted,
  normalizeRecoveryCode,
  parseAuditKind,
  parseConfidence,
  parsePrivacyMode,
  passphraseScore,
  postureIsHealthy,
  redactRecoveryCode,
  severityForConfidence,
  severityRank,
  stableChecksum,
  summarizePosture,
  truncateText,
  validatePassphrasePolicy,
  validatePrivacyMode,
  validateRecoveryCodeInput,
  validateSealedEnvelope,
  validationIssue,
  type AuditEntryWire,
  type PrivacyPostureWire,
  type ScanFindingWire,
} from "../src/features/v6-security-privacy/types";
import {
  DEFAULT_DETECTION_RULES,
  containsSecret,
  findingsByKind,
  highEntropyCandidates,
  lineOf,
  looksHighEntropy,
  redactPreview,
  ruleIds,
  scanText,
  shannonEntropy,
  summarizeFindings,
  validateRules,
  type DetectionRule,
} from "../src/features/v6-security-privacy/scanning";
import {
  DEFAULT_REDACTION_RULES,
  mergeRules,
  policyPreview,
  redactText,
  redactValue,
  ruleSpans,
  spanSignature,
  validateRedactionRules,
  type RedactionRule,
} from "../src/features/v6-security-privacy/redaction";
import {
  MAX_HISTORY,
  actionLabel,
  activeFinding,
  can,
  createSecurityStore,
  findingCount,
  futureDepth,
  historyDepth,
  initialSecurityState,
  lastHistoryLabel,
  makeStatus,
  modeSummary,
  reduceSecurity,
  replayActions,
  rotationIssues,
  rotationReady,
  type SecurityPrivacyAction,
  type SecurityPrivacyState,
} from "../src/features/v6-security-privacy/state";
import {
  ROUTE_AUDIT_QUERY,
  ROUTE_KEYRING_ROTATE,
  ROUTE_POSTURE,
  ROUTE_SCAN,
  SECURITY_ROUTES,
  SecurityClient,
  SecurityClientError,
  describeClientError,
  envelopeData,
  envelopeOf,
  isRedactedAccess,
  issuesFromError,
  padRequestId,
  queryString,
  routeUrl,
  sealedEnvelopeSize,
  type Transport,
} from "../src/features/v6-security-privacy/api";

const AWS_KEY = "AKIAIOSFODNN7EXAMPLE";
const GITHUB_TOKEN = "ghp_" + "a1B2c3D4e5".repeat(4);
const JWT =
  "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U";
const PASSPHRASE = "correct horse battery staple!";

function posture(
  overrides: Partial<PrivacyPostureWire> = {},
): PrivacyPostureWire {
  return {
    mode: PrivacyMode.NORMAL,
    capabilities: ["secret.read", "scan"],
    locked: false,
    slots: 1,
    active_generation: 1,
    records: 2,
    recovery_issued: 3,
    recovery_available: 2,
    audit_events: 4,
    audit_head: "a".repeat(64),
    checksum: "b".repeat(64),
    ...overrides,
  };
}

function finding(overrides: Partial<ScanFindingWire> = {}): ScanFindingWire {
  return {
    rule_id: "aws.access_key",
    kind: SecretKind.API_KEY,
    confidence: Confidence.HIGH,
    start: 4,
    end: 24,
    line: 1,
    preview: "AK****LE",
    ...overrides,
  };
}

test("privacy mode guards accept known values and reject others", () => {
  assert.equal(isPrivacyMode("normal"), true);
  assert.equal(isPrivacyMode("OPEN"), false);
  assert.equal(isPrivacyMode(5), false);
  assert.equal(parsePrivacyMode(" LOCKED "), PrivacyMode.LOCKED);
  assert.throws(() => parsePrivacyMode("open"), /Unknown privacy mode/);
  assert.equal(parsePrivacyMode(PrivacyMode.REDACTED), PrivacyMode.REDACTED);
});

test("privacy capability guards mirror the backend vocabulary", () => {
  assert.equal(isPrivacyCapability("secret.read"), true);
  assert.equal(isPrivacyCapability("root"), false);
  for (const mode of [
    PrivacyMode.NORMAL,
    PrivacyMode.REDACTED,
    PrivacyMode.LOCKED,
  ]) {
    const grants = capabilitiesForMode(mode);
    assert.deepEqual(
      grants,
      [...grants].sort((left, right) => left.localeCompare(right)),
    );
    for (const capability of grants) {
      assert.equal(allowsCapability(mode, capability), true);
    }
  }
  assert.equal(
    allowsCapability(PrivacyMode.REDACTED, PrivacyCapability.READ_SECRET),
    false,
  );
  assert.equal(
    allowsCapability(PrivacyMode.LOCKED, PrivacyCapability.VIEW_AUDIT),
    true,
  );
  assert.equal(
    allowsCapability(PrivacyMode.LOCKED, PrivacyCapability.SCAN),
    false,
  );
});

test("mode labels and descriptions are stable for every mode", () => {
  for (const mode of [
    PrivacyMode.NORMAL,
    PrivacyMode.REDACTED,
    PrivacyMode.LOCKED,
  ]) {
    assert.ok(modeLabel(mode).length > 0);
    assert.ok(modeDescription(mode).length > 0);
    assert.equal(modeRestricted(mode), mode !== PrivacyMode.NORMAL);
  }
  assert.equal(modeLabel(PrivacyMode.LOCKED), "Locked");
});

test("confidence ordering and severity mapping", () => {
  assert.equal(confidenceRank(Confidence.HIGH), 2);
  assert.equal(confidenceDominates(Confidence.HIGH, Confidence.MEDIUM), true);
  assert.equal(confidenceDominates(Confidence.LOW, Confidence.MEDIUM), false);
  assert.equal(highestConfidence([]), Confidence.LOW);
  assert.equal(highestConfidence(["low", "high", "medium"]), Confidence.HIGH);
  assert.equal(isConfidence("medium"), true);
  assert.equal(isConfidence("certain"), false);
  assert.equal(parseConfidence("HIGH"), Confidence.HIGH);
  assert.throws(() => parseConfidence("certain"));
  assert.equal(severityForConfidence(Confidence.HIGH), Severity.ERROR);
  assert.equal(severityForConfidence(Confidence.MEDIUM), Severity.WARNING);
  assert.equal(severityForConfidence(Confidence.LOW), Severity.INFO);
  assert.equal(severityRank(Severity.ERROR), 3);
});

test("audit kinds parse and have unique labels", () => {
  for (const kind of Object.values(AuditKind)) {
    assert.equal(isAuditKind(kind), true);
    assert.equal(parseAuditKind(kind), kind);
    assert.ok(auditLabel(kind).length > 0);
  }
  assert.equal(isAuditKind("mode.exploded"), false);
  assert.throws(() => parseAuditKind("mode.exploded"));
  const labels = Object.values(AuditKind).map(auditLabel);
  assert.equal(new Set(labels).size, labels.length);
});

test("recovery status guards", () => {
  assert.equal(isRecoveryStatus("consumed"), true);
  assert.equal(isRecoveryStatus("maybe"), false);
});

test("maskSecret never returns the whole secret", () => {
  assert.equal(maskSecret(""), "");
  assert.equal(maskSecret("abc"), "****");
  assert.equal(maskSecret("short"), "****");
  assert.equal(maskSecret(AWS_KEY), `AK${MASK_CHAR.repeat(4)}LE`);
  assert.equal(maskSecret("abcdefghij", 3), "abc****hij");
  assert.ok(!maskSecret("super-secret-token-value").includes("super-secret"));
  assert.throws(() => maskSecret(5 as unknown as string));
  assert.throws(() => maskSecret("value", -1));
});

test("recovery code helpers round-trip and validate", () => {
  const compact = "ABCDEFGHJKLMNPQR";
  assert.equal(RECOVERY_LENGTH, 16);
  assert.equal(groupRecoveryCode(compact), "ABCD-EFGH-JKLM-NPQR");
  assert.equal(normalizeRecoveryCode(" abcd efgh jklm npqr "), compact);
  assert.equal(isRecoveryCode("ABCD-EFGH-JKLM-NPQR"), true);
  assert.equal(isRecoveryCode(compact), false);
  assert.equal(
    redactRecoveryCode("ABCD-EFGH-JKLM-NPQR"),
    "ABCD-****-****-****",
  );
  assert.throws(() => normalizeRecoveryCode("ABCD"));
  assert.throws(() => normalizeRecoveryCode("ABCD-EFGH-JKLM-NPQI"));
  assert.throws(() => groupRecoveryCode("ABC"));
});

test("identifier and digest guards", () => {
  assert.equal(isValidId("sec-000001"), true);
  assert.equal(isValidId("sec:000001"), true);
  assert.equal(isValidId("-bad"), false);
  assert.equal(isValidDigest("a".repeat(64)), true);
  assert.equal(isValidDigest("A".repeat(64)), false);
});

test("text and size helpers", () => {
  assert.equal(truncateText("abcdef", 10), "abcdef");
  assert.equal(truncateText("abcdef", 4), "abc…");
  assert.equal(truncateText("abcdef", 0), "");
  assert.equal(formatBytes(0), "0 B");
  assert.equal(formatBytes(512), "512 B");
  assert.equal(formatBytes(2048), "2.0 KB");
  assert.equal(formatBytes(5 * 1024 * 1024), "5.0 MB");
  assert.equal(formatBytes(Number.NaN), "0 B");
  assert.equal(clampLimit(0), 1);
  assert.equal(clampLimit(10_000), 500);
  assert.equal(clampLimit(Number.NaN), 50);
});

test("canonical JSON is key-sorted and checksums are stable", () => {
  assert.equal(
    canonicalJson({ b: 2, a: [1, { d: 4, c: 3 }] }),
    '{"a":[1,{"c":3,"d":4}],"b":2}',
  );
  assert.deepEqual(jsonNormalize({ x: Number.POSITIVE_INFINITY }), { x: null });
  assert.equal(stableChecksum({ a: 1 }), stableChecksum({ a: 1 }));
  assert.notEqual(stableChecksum({ a: 1 }), stableChecksum({ a: 2 }));
  assert.match(stableChecksum({}), /^[0-9a-f]{8}$/);
});

test("API metadata and envelope guards", () => {
  assert.equal(API_VERSION, "6.0");
  const meta = makeApiMeta({ requestId: "sec-000001", total: 2 });
  assert.equal(meta.version, API_VERSION);
  assert.throws(() => makeApiMeta({ page: 0 }));
  assert.throws(() => makeApiMeta({ total: -1 }));
  const fromWire = apiMetaFromWire({
    request_id: "sec-000009",
    page: 2,
    per_page: 5,
  });
  assert.deepEqual(
    [fromWire.requestId, fromWire.page, fromWire.perPage],
    ["sec-000009", 2, 5],
  );
  assert.equal(isApiEnvelope({ data: 1, meta: {} }), true);
  assert.equal(isApiEnvelope({ data: 1 }), false);
  assert.equal(isApiFailure({ error: { code: "x", message: "y" } }), true);
  assert.equal(isApiFailure({ error: { code: "x" } }), false);
  assert.equal(isApiFailure(null), false);
  assert.throws(() => makeApiFailure("", "message"));
});

test("validation issue helpers", () => {
  const issue = validationIssue("invalid_mode", "Unsupported mode", "mode");
  assert.equal(formatIssue(issue), "mode: invalid_mode (Unsupported mode)");
  assert.equal(
    formatIssue(validationIssue("code", "message")),
    "code: message",
  );
  assert.equal(firstIssue([]), null);
  assert.equal(firstIssue([issue])?.code, "invalid_mode");
  assert.equal(issuesAt([issue], "mode").length, 1);
  assert.equal(issuesAt([issue], "other").length, 0);
  assert.throws(() => validationIssue("", "message"));
});

test("privacy mode validation reports structured issues", () => {
  assert.deepEqual(validatePrivacyMode(undefined), []);
  assert.deepEqual(validatePrivacyMode("normal"), []);
  const issues = validatePrivacyMode("open");
  assert.equal(issues.length, 1);
  assert.equal(issues[0].code, "invalid_mode");
});

test("recovery code input validation", () => {
  assert.deepEqual(validateRecoveryCodeInput("ABCD-EFGH-JKLM-NPQR"), []);
  assert.equal(validateRecoveryCodeInput(5)[0].code, "invalid_type");
  const issues = validateRecoveryCodeInput("ABCD");
  assert.equal(issues[0].code, "invalid_recovery_code");
});

test("passphrase policy and score", () => {
  assert.deepEqual(validatePassphrasePolicy(PASSPHRASE), []);
  assert.equal(validatePassphrasePolicy(5)[0].code, "invalid_type");
  const weak = validatePassphrasePolicy("short");
  assert.equal(weak[0].code, "weak_passphrase");
  const repeated = validatePassphrasePolicy("aaaaaaaaaaaaaa");
  assert.ok(repeated.some((issue) => issue.code === "weak_passphrase"));
  assert.equal(validatePassphrasePolicy("x".repeat(300))[0].code, "too_long");
  assert.equal(passphraseScore(""), 0);
  assert.equal(passphraseScore("short"), 0);
  assert.ok(passphraseScore(PASSPHRASE) >= 2);
  assert.equal(passphraseScore("Aa1!Aa1!Aa1!Aa1!"), 4);
});

test("envelope validation catches missing, unknown and weak fields", () => {
  const valid = {
    v: 1,
    alg: "hmac-sha256-ctr",
    kdf: "pbkdf2-hmac-sha256",
    i: 120_000,
    salt: "c2FsdA",
    nonce: "bm9uY2U",
    ct: "",
    tag: "dGFn",
  };
  assert.deepEqual(validateSealedEnvelope(valid), []);
  const missing = validateSealedEnvelope({ v: 1 });
  assert.ok(missing.some((issue) => issue.code === "missing_field"));
  const unknown = validateSealedEnvelope({ ...valid, extra: true });
  assert.ok(unknown.some((issue) => issue.code === "unknown_field"));
  const weak = validateSealedEnvelope({ ...valid, v: 2, i: 10 });
  assert.ok(weak.some((issue) => issue.code === "unsupported_version"));
  assert.ok(weak.some((issue) => issue.code === "invalid_iterations"));
  assert.equal(validateSealedEnvelope("text")[0].code, "invalid_type");
});

test("posture helpers summarize the security state", () => {
  const healthy = posture();
  assert.equal(postureIsHealthy(healthy), true);
  assert.equal(postureIsHealthy(posture({ locked: true })), false);
  assert.equal(
    summarizePosture(healthy),
    "Normal · 2 sealed · recovery 2/3 · audit 4",
  );
});

test("finding and audit entry rendering is masked", () => {
  const description = describeFinding(finding());
  assert.ok(description.includes("aws.access_key"));
  assert.ok(description.includes("AK****LE"));
  assert.ok(!description.includes(AWS_KEY));
  const entry: AuditEntryWire = {
    sequence: 3,
    kind: AuditKind.MODE_CHANGED,
    subject: "ks-000001",
    details: { from: "normal", to: "locked" },
    severity: Severity.WARNING,
    previous: "a".repeat(64),
    checksum: "b".repeat(64),
  };
  assert.equal(auditEntryLabel(entry), "#3 Privacy mode changed · ks-000001");
});

test("shannon entropy and high-entropy heuristics", () => {
  assert.equal(shannonEntropy(""), 0);
  assert.equal(shannonEntropy("aaaa"), 0);
  assert.ok(Math.abs(shannonEntropy("abcd") - 2) < 1e-9);
  assert.equal(looksHighEntropy("aB3xK9mQ2pL7vN4rT8wY1zC6"), true);
  assert.equal(looksHighEntropy("short"), false);
  assert.equal(looksHighEntropy("a".repeat(40)), false);
  const random = "aB3xK9mQ2pL7vN4rT8wY1zC6qW5eR0tU";
  const text = `prefix ${random} suffix`;
  const spans = highEntropyCandidates(text);
  assert.ok(spans.length >= 1);
  assert.equal(text.slice(spans[0].start, spans[0].end), random);
});

test("lineOf counts newlines and bounds offsets", () => {
  const text = "one\ntwo\nthree";
  assert.equal(lineOf(text, 0), 1);
  assert.equal(lineOf(text, 4), 2);
  assert.equal(lineOf(text, 9), 3);
  assert.throws(() => lineOf(text, 99));
});

test("default detection rules are unique and valid", () => {
  assert.deepEqual(validateRules(DEFAULT_DETECTION_RULES), []);
  assert.deepEqual(
    ruleIds(DEFAULT_DETECTION_RULES),
    [...ruleIds(DEFAULT_DETECTION_RULES)].sort(),
  );
  const duplicate = validateRules([
    DEFAULT_DETECTION_RULES[0],
    DEFAULT_DETECTION_RULES[0],
  ]);
  assert.equal(duplicate.length, 1);
  assert.match(duplicate[0], /duplicate rule id/);
});

test("scanText detects the default secret families", () => {
  const text = [
    `aws ${AWS_KEY}`,
    `github ${GITHUB_TOKEN}`,
    `jwt ${JWT}`,
    "-----BEGIN RSA PRIVATE KEY-----",
    "password = hunter2hunter2",
    "Authorization: Bearer abcdefghijklmnop",
  ].join("\n");
  const findings = scanText(text, DEFAULT_DETECTION_RULES, {
    includeEntropy: false,
  });
  const ids = new Set(findings.map((entry) => entry.rule_id));
  for (const expected of [
    "aws.access_key",
    "github.token",
    "jwt.compact",
    "private_key.block",
    "password.assignment",
    "bearer.token",
  ]) {
    assert.ok(ids.has(expected), `missing ${expected}`);
  }
  for (const entry of findings) {
    assert.ok(!entry.preview.includes(AWS_KEY));
    assert.ok(!entry.preview.includes(GITHUB_TOKEN));
    assert.ok(!entry.preview.includes(JWT));
    assert.ok(entry.line >= 1);
  }
});

test("scanText returns sorted non-overlapping findings", () => {
  const text = `${AWS_KEY} then ${GITHUB_TOKEN} then ${JWT}`;
  const findings = scanText(text, DEFAULT_DETECTION_RULES, {
    includeEntropy: false,
  });
  assert.ok(findings.length >= 3);
  for (let index = 1; index < findings.length; index += 1) {
    assert.ok(findings[index - 1].end <= findings[index].start);
  }
});

test("scanText resolves overlaps in favour of stronger confidence", () => {
  const findings = scanText(
    `password = ${GITHUB_TOKEN}`,
    DEFAULT_DETECTION_RULES,
    {
      includeEntropy: false,
    },
  );
  assert.ok(findings.some((entry) => entry.rule_id === "github.token"));
  assert.ok(!findings.some((entry) => entry.rule_id === "password.assignment"));
});

test("scanText entropy toggle, limit and custom rules", () => {
  const random = "aB3xK9mQ2pL7vN4rT8wY1zC6qW5eR0tU";
  assert.ok(
    scanText(random, DEFAULT_DETECTION_RULES, { includeEntropy: true }).some(
      (entry) => entry.kind === SecretKind.HIGH_ENTROPY,
    ),
  );
  assert.ok(
    !scanText(random, DEFAULT_DETECTION_RULES, { includeEntropy: false }).some(
      (entry) => entry.kind === SecretKind.HIGH_ENTROPY,
    ),
  );
  const repeated = Array.from({ length: 5 }, () => AWS_KEY).join(" ");
  assert.equal(
    scanText(repeated, DEFAULT_DETECTION_RULES, {
      includeEntropy: false,
      limit: 2,
    }).length,
    2,
  );
  assert.throws(() =>
    scanText(repeated, DEFAULT_DETECTION_RULES, { limit: 0 }),
  );
  const custom: DetectionRule = {
    id: "custom.pin",
    kind: SecretKind.PASSWORD,
    pattern: /pin=(\d{4})/g,
    confidence: Confidence.HIGH,
    description: "PIN",
    secretGroup: 1,
    replacement: "[redacted]",
  };
  const customFindings = scanText("pin=1234", [custom], {
    includeEntropy: false,
  });
  assert.equal(customFindings.length, 1);
  assert.equal(customFindings[0].preview, "****");
  assert.equal(customFindings[0].start, 4);
});

test("scanText rejects non-text input", () => {
  assert.throws(() => scanText(5 as unknown as string), /must be text/);
});

test("containsSecret only reacts to medium or higher confidence", () => {
  assert.equal(containsSecret(`here ${AWS_KEY}`), true);
  assert.equal(containsSecret("plain prose about cats"), false);
  assert.equal(containsSecret("recovery ABCD-EFGH-JKLM-NPQR"), false);
});

test("summarizeFindings aggregates by kind and confidence", () => {
  const findings = scanText(
    `${AWS_KEY} ${GITHUB_TOKEN}`,
    DEFAULT_DETECTION_RULES,
    {
      includeEntropy: false,
    },
  );
  const summary = summarizeFindings(findings);
  assert.equal(summary.total, findings.length);
  assert.ok((summary.by_kind.api_key ?? 0) >= 1);
  assert.equal(summary.highest, Confidence.HIGH);
  assert.deepEqual(summarizeFindings([]), {
    total: 0,
    by_kind: {},
    by_confidence: {},
    highest: Confidence.LOW,
  });
});

test("redactPreview masks findings and truncates", () => {
  const text = `before ${AWS_KEY} after`;
  const findings = scanText(text, DEFAULT_DETECTION_RULES, {
    includeEntropy: false,
  });
  const preview = redactPreview(text, findings);
  assert.ok(!preview.includes(AWS_KEY));
  assert.ok(preview.includes("[redacted]"));
  assert.ok(preview.startsWith("before"));
  assert.ok(redactPreview("word ".repeat(100), [], 20).length <= 20);
});

test("findingsByKind filters findings", () => {
  const findings = scanText(
    `${AWS_KEY} ${GITHUB_TOKEN}`,
    DEFAULT_DETECTION_RULES,
    {
      includeEntropy: false,
    },
  );
  assert.ok(findingsByKind(findings, SecretKind.API_KEY).length >= 1);
  assert.equal(findingsByKind(findings, SecretKind.JWT).length, 0);
});

test("redaction rules report spans for their capture group", () => {
  const rule: RedactionRule = {
    id: "api.key",
    pattern: /key=(\w+)/g,
    replacement: "[redacted]",
    group: 1,
    description: "API keys",
  };
  assert.deepEqual(ruleSpans("key=abc123 key=def456", rule), [
    { start: 4, end: 10 },
    { start: 15, end: 21 },
  ]);
  const fallback: RedactionRule = { ...rule, group: 9 };
  assert.deepEqual(ruleSpans("key=abc123", fallback), [{ start: 0, end: 10 }]);
});

test("redactText masks the default secret families with spans", () => {
  const text = `password=hunter2hunter2 bearer abcdefghijklmnop aws=${AWS_KEY} jwt=${JWT} code=ABCD-EFGH-JKLM-NPQR`;
  const result = redactText(text);
  for (const secret of [
    "hunter2hunter2",
    "abcdefghijklmnop",
    AWS_KEY,
    JWT,
    "ABCD-EFGH-JKLM-NPQR",
  ]) {
    assert.ok(!(result.text ?? "").includes(secret), `leaked ${secret}`);
  }
  assert.ok(result.replacements >= 5);
  assert.equal(result.spans.length, result.replacements);
  const total = Object.values(result.counts).reduce(
    (sum, value) => sum + value,
    0,
  );
  assert.equal(total, result.replacements);
});

test("redactText spans align with the original text", () => {
  const text = `before ${AWS_KEY} after`;
  const result = redactText(text);
  assert.equal(result.spans.length, 1);
  const span = result.spans[0];
  assert.equal(text.slice(span.start, span.end), AWS_KEY);
  assert.equal(span.original_length, AWS_KEY.length);
  assert.equal(result.text, `before ${span.replacement} after`);
});

test("redactText resolves overlaps by declaration order", () => {
  const text = "token=abcdef1234567890";
  const first: RedactionRule = {
    id: "a.first",
    pattern: /token=([a-z0-9]+)/g,
    replacement: "[redacted]",
    group: 1,
    description: "first",
  };
  const second: RedactionRule = {
    id: "b.second",
    pattern: /([a-z0-9]{10,})/g,
    replacement: "[redacted]",
    group: 1,
    description: "second",
  };
  assert.deepEqual(
    redactText(text, [first, second]).spans.map((span) => span.rule_id),
    ["a.first"],
  );
  assert.deepEqual(
    redactText(text, [second, first]).spans.map((span) => span.rule_id),
    ["b.second"],
  );
});

test("redactText keeps adjacent matches and handles clean text", () => {
  const rule: RedactionRule = {
    id: "digit.run",
    pattern: /\d+/g,
    replacement: "[redacted]",
    group: 0,
    description: "digits",
  };
  const result = redactText("12ab34", [rule]);
  assert.equal(result.text, "[redacted]ab[redacted]");
  assert.equal(result.spans.length, 2);
  const clean = redactText("nothing sensitive here");
  assert.equal(clean.text, "nothing sensitive here");
  assert.equal(clean.replacements, 0);
});

test("redactText rejects non-text input", () => {
  assert.throws(() => redactText(5 as unknown as string), /must be text/);
});

test("policyPreview truncates redacted text", () => {
  const preview = policyPreview(
    "word ".repeat(100),
    DEFAULT_REDACTION_RULES,
    30,
  );
  assert.ok(preview.length <= 30);
  assert.ok(preview.endsWith("…"));
});

test("redactValue walks nested structures", () => {
  const rendered = redactValue({
    outer: [`token ${AWS_KEY}`, { inner: "clean" }],
    count: 3,
  });
  assert.ok(!JSON.stringify(rendered).includes(AWS_KEY));
  assert.equal((rendered as { count: number }).count, 3);
  assert.deepEqual(redactValue({ a: { b: { c: [1, 2] } } }), {
    a: { b: { c: [1, 2] } },
  });
});

test("mergeRules keeps the first rule per id", () => {
  const first: RedactionRule = {
    id: "shared",
    pattern: /a/g,
    replacement: "<a>",
    group: 0,
    description: "",
  };
  const second: RedactionRule = { ...first, pattern: /b/g, replacement: "<b>" };
  const merged = mergeRules([first], [second]);
  assert.equal(merged.length, 1);
  assert.equal(merged[0].replacement, "<a>");
});

test("redaction rule validation flags duplicates", () => {
  assert.deepEqual(validateRedactionRules(DEFAULT_REDACTION_RULES), []);
  const rule = DEFAULT_REDACTION_RULES[0];
  assert.match(validateRedactionRules([rule, rule])[0], /duplicate/);
});

test("span signatures are deterministic", () => {
  const first = redactText(`key ${AWS_KEY}`);
  const second = redactText(`key ${AWS_KEY}`);
  assert.equal(spanSignature(first), spanSignature(second));
  assert.notEqual(spanSignature(first), spanSignature(redactText("clean")));
});

test("initial state is normal with a full capability set", () => {
  const state = initialSecurityState();
  assert.equal(state.mode, PrivacyMode.NORMAL);
  assert.equal(
    state.capabilities.length,
    capabilitiesForMode(PrivacyMode.NORMAL).length,
  );
  assert.equal(state.past.length, 0);
  assert.equal(state.rotation.open, false);
  assert.equal(state.status.text, "Ready");
});

test("mode changes update capabilities and record history", () => {
  const state = reduceSecurity(initialSecurityState(), {
    type: "mode/set",
    mode: PrivacyMode.LOCKED,
    at: 7,
  });
  assert.equal(state.mode, PrivacyMode.LOCKED);
  assert.equal(state.capabilities.includes(PrivacyCapability.SCAN), false);
  assert.equal(state.status.at, 7);
  assert.equal(state.past.length, 1);
  assert.equal(state.revision, 1);
  assert.equal(historyDepth(state), 1);
  assert.equal(lastHistoryLabel(state), "mode:locked");
  const unchanged = reduceSecurity(state, {
    type: "mode/set",
    mode: PrivacyMode.LOCKED,
  });
  assert.equal(unchanged, state);
});

test("can() checks the granted capabilities", () => {
  const state = reduceSecurity(initialSecurityState(), {
    type: "mode/set",
    mode: PrivacyMode.REDACTED,
  });
  assert.equal(can(state, PrivacyCapability.SCAN), true);
  assert.equal(can(state, PrivacyCapability.READ_SECRET), false);
});

test("posture updates are not recorded in history", () => {
  const state = reduceSecurity(initialSecurityState(), {
    type: "posture/set",
    posture: posture({ mode: PrivacyMode.REDACTED }),
  });
  assert.equal(state.mode, PrivacyMode.REDACTED);
  assert.equal(state.posture?.records, 2);
  assert.equal(state.past.length, 0);
  assert.equal(
    modeSummary(state),
    "Redacted · 2 sealed · recovery 2/3 · audit 4",
  );
});

test("scan results drive selection with clamping", () => {
  const result = {
    findings: [
      finding(),
      finding({ rule_id: "jwt.compact", start: 30, end: 50 }),
    ],
    summary: {
      total: 2,
      by_kind: {},
      by_confidence: {},
      highest: Confidence.HIGH,
    },
    redacted_preview: "…",
    text_length: 60,
  };
  let state = reduceSecurity(initialSecurityState(), {
    type: "scan/success",
    result,
  });
  assert.equal(findingCount(state), 2);
  assert.equal(activeFinding(state)?.rule_id, "aws.access_key");
  state = reduceSecurity(state, { type: "scan/move", delta: 1 });
  assert.equal(activeFinding(state)?.rule_id, "jwt.compact");
  state = reduceSecurity(state, { type: "scan/move", delta: 5 });
  assert.equal(activeFinding(state)?.rule_id, "jwt.compact");
  state = reduceSecurity(state, { type: "scan/select", index: -3 });
  assert.equal(activeFinding(state)?.rule_id, "aws.access_key");
  state = reduceSecurity(state, { type: "scan/clear" });
  assert.equal(state.scan, null);
  assert.equal(activeFinding(state), null);
  assert.equal(findingCount(state), 0);
});

test("scan loading keeps a transient status without history", () => {
  const state = reduceSecurity(initialSecurityState(), {
    type: "scan/loading",
  });
  assert.equal(state.status.text, "Scanning…");
  assert.equal(state.past.length, 0);
});

test("rotation dialog validates before submitting", () => {
  let state = reduceSecurity(initialSecurityState(), { type: "rotation/open" });
  assert.equal(state.rotation.open, true);
  assert.equal(state.rotation.stage, "editing");
  state = reduceSecurity(state, { type: "rotation/submit" });
  assert.equal(state.rotation.stage, "error");
  assert.ok(state.issues.length > 0);
  state = reduceSecurity(state, { type: "rotation/close" });
  assert.equal(state.rotation.open, false);
});

test("rotation fields drive readiness and submit", () => {
  let state = reduceSecurity(initialSecurityState(), { type: "rotation/open" });
  state = reduceSecurity(state, {
    type: "rotation/field",
    field: "oldPassphrase",
    value: PASSPHRASE,
  });
  state = reduceSecurity(state, {
    type: "rotation/field",
    field: "newPassphrase",
    value: "a brand new passphrase 42!",
  });
  assert.equal(rotationReady(state.rotation), false);
  assert.ok(
    rotationIssues(state.rotation).some(
      (issue) => issue.code === "passphrase_mismatch",
    ),
  );
  state = reduceSecurity(state, {
    type: "rotation/field",
    field: "confirmPassphrase",
    value: "a brand new passphrase 42!",
  });
  assert.equal(rotationReady(state.rotation), true);
  state = reduceSecurity(state, { type: "rotation/submit" });
  assert.equal(state.rotation.stage, "submitting");
  state = reduceSecurity(state, {
    type: "rotation/success",
    result: {
      key_id: "dk-000001",
      old_slot: "ks-000001",
      new_slot: "ks-000002",
      generation: 2,
      rewrapped_keys: 1,
      records_untouched: 3,
      audit_sequence: 9,
    },
  });
  assert.equal(state.rotation.stage, "done");
  assert.equal(state.rotation.result?.generation, 2);
  assert.equal(state.status.tone, "success");
  assert.equal(state.past.length, 1);
});

test("rotation errors surface in the dialog and status", () => {
  const state = reduceSecurity(initialSecurityState(), {
    type: "rotation/error",
    message: "Envelope authentication failed",
  });
  assert.equal(state.rotation.stage, "error");
  assert.equal(state.rotation.error, "Envelope authentication failed");
  assert.equal(state.status.tone, "error");
});

test("recovery issuance and outcome are tracked without plaintext in history", () => {
  let state = reduceSecurity(initialSecurityState(), {
    type: "recovery/issue",
    codes: ["ABCD-EFGH-JKLM-NPQR", "2345-6789-ABCD-EFGH"],
  });
  assert.equal(state.recovery.codes.length, 2);
  state = reduceSecurity(state, {
    type: "recovery/outcome",
    outcome: {
      status: "consumed",
      record_id: "rc-000001",
      remaining: 1,
      message: "Consumed",
    },
  });
  assert.equal(state.recovery.outcome?.status, "consumed");
  assert.equal(state.status.tone, "success");
  state = reduceSecurity(state, { type: "recovery/clear" });
  assert.deepEqual(state.recovery, { codes: [], outcome: null });
});

test("audit and issue updates replace transient state", () => {
  const entry: AuditEntryWire = {
    sequence: 1,
    kind: AuditKind.KEYRING_CREATED,
    subject: "ks-000001",
    details: {},
    severity: Severity.SUCCESS,
    previous: "",
    checksum: "a".repeat(64),
  };
  let state = reduceSecurity(initialSecurityState(), {
    type: "audit/set",
    entries: [entry],
  });
  assert.equal(state.audit.length, 1);
  state = reduceSecurity(state, {
    type: "issues/set",
    issues: [{ code: "weak", message: "Weak", path: "passphrase" }],
  });
  assert.equal(state.issues.length, 1);
  state = reduceSecurity(state, {
    type: "status/set",
    text: "Saved",
    tone: "success",
  });
  assert.equal(state.status.text, "Saved");
  assert.equal(state.past.length, 0);
});

test("history undo and redo restore prior cores", () => {
  let state = reduceSecurity(initialSecurityState(), {
    type: "mode/set",
    mode: PrivacyMode.LOCKED,
  });
  state = reduceSecurity(state, { type: "history/undo" });
  assert.equal(state.mode, PrivacyMode.NORMAL);
  assert.equal(futureDepth(state), 1);
  state = reduceSecurity(state, { type: "history/redo" });
  assert.equal(state.mode, PrivacyMode.LOCKED);
  assert.equal(historyDepth(state), 1);
  state = reduceSecurity(state, { type: "history/clear" });
  assert.equal(historyDepth(state), 0);
  assert.equal(futureDepth(state), 0);
});

test("history is bounded", () => {
  let state = initialSecurityState();
  for (let index = 0; index < MAX_HISTORY + 5; index += 1) {
    state = reduceSecurity(state, {
      type: "mode/set",
      mode: index % 2 === 0 ? PrivacyMode.REDACTED : PrivacyMode.NORMAL,
    });
  }
  assert.equal(state.past.length, MAX_HISTORY);
});

test("hydrate replaces the core and clears history", () => {
  const core = {
    ...initialSecurityState(),
    mode: PrivacyMode.REDACTED,
    revision: 4,
  };
  const state = reduceSecurity(initialSecurityState(), {
    type: "state/hydrate",
    state: core,
  });
  assert.equal(state.mode, PrivacyMode.REDACTED);
  assert.equal(state.revision, 4);
  assert.equal(state.past.length, 0);
});

test("replayActions folds a script deterministically", () => {
  const actions: SecurityPrivacyAction[] = [
    { type: "mode/set", mode: PrivacyMode.REDACTED },
    { type: "scan/loading" },
    { type: "mode/set", mode: PrivacyMode.NORMAL },
  ];
  const state = replayActions(initialSecurityState(), actions);
  assert.equal(state.mode, PrivacyMode.NORMAL);
  assert.equal(state.past.length, 2);
  assert.deepEqual(replayActions(initialSecurityState(), actions), state);
});

test("action labels describe the important transitions", () => {
  assert.equal(
    actionLabel({ type: "mode/set", mode: PrivacyMode.LOCKED }),
    "Set mode locked",
  );
  assert.equal(actionLabel({ type: "scan/clear" }), "scan/clear");
  assert.equal(actionLabel({ type: "status/set", text: "Hello" }), "Hello");
});

test("makeStatus builds a bounded status message", () => {
  assert.deepEqual(makeStatus("Ready", "info", 3), {
    text: "Ready",
    tone: "info",
    at: 3,
  });
});

test("zustand store dispatches through the reducer", () => {
  const store = createSecurityStore();
  assert.equal(store.getState().mode, PrivacyMode.NORMAL);
  store.dispatch({ type: "mode/set", mode: PrivacyMode.LOCKED });
  assert.equal(store.getState().mode, PrivacyMode.LOCKED);
  assert.equal(
    store.getState().capabilities.includes(PrivacyCapability.SCAN),
    false,
  );
  assert.equal(store.store.getState().past.length, 1);
});

test("query strings are key-sorted and skip undefined values", () => {
  assert.equal(queryString({ b: 2, a: 1, c: undefined }), "?a=1&b=2");
  assert.equal(queryString(), "");
  assert.equal(queryString({ q: "a b" }), "?q=a%20b");
});

test("route urls join base and path without duplicate slashes", () => {
  assert.equal(
    routeUrl("local://security/", "/security.posture", { limit: 5 }),
    "local://security/security.posture?limit=5",
  );
  assert.equal(routeUrl("local://security", "scan"), "local://security/scan");
});

test("request ids are zero padded", () => {
  assert.equal(padRequestId(1), "sec-000001");
  assert.equal(padRequestId(42, "v6"), "v6-000042");
});

test("envelope helpers wrap data with metadata", () => {
  const envelope = envelopeOf(
    { ok: true },
    { requestId: "sec-000001", total: 2 },
  );
  assert.deepEqual(envelopeData(envelope), { ok: true });
  assert.equal(envelope.meta.requestId, "sec-000001");
  assert.equal(envelope.meta.total, 2);
});

test("sealed envelope size sums encoded parts", () => {
  assert.equal(
    sealedEnvelopeSize({
      v: 1,
      alg: "hmac-sha256-ctr",
      kdf: "pbkdf2-hmac-sha256",
      i: 120_000,
      salt: "abcd",
      nonce: "efgh",
      ct: "ijklmn",
      tag: "opqr",
    }),
    18,
  );
});

test("redacted access helper", () => {
  const base = {
    record_id: "sec-000001",
    name: "api-key",
    value: "value",
    redacted: false,
    mode: PrivacyMode.NORMAL,
  } as const;
  assert.equal(isRedactedAccess(base), false);
  assert.equal(isRedactedAccess({ ...base, redacted: true }), true);
  assert.equal(isRedactedAccess({ ...base, value: "[redacted]" }), true);
});

test("client error helpers", () => {
  const error = new SecurityClientError("privacy_locked", "Locked", 403, {
    issues: [{ code: "locked", message: "Locked", path: "mode" }, "ignored"],
  });
  assert.equal(describeClientError(error), "privacy_locked (403): Locked");
  assert.deepEqual(issuesFromError(error), [
    { code: "locked", message: "Locked", path: "mode" },
  ]);
  assert.deepEqual(issuesFromError(new SecurityClientError("x", "y")), []);
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}

function envelope<T>(data: T): { data: T; meta: Record<string, unknown> } {
  return {
    data,
    meta: {
      request_id: "sec-000001",
      page: 1,
      per_page: 50,
      total: 1,
      etag: 'W/"abc"',
      version: API_VERSION,
    },
  };
}

test("security routes are complete and unique", () => {
  assert.equal(new Set(SECURITY_ROUTES).size, SECURITY_ROUTES.length);
  assert.ok(SECURITY_ROUTES.includes(ROUTE_POSTURE));
  assert.ok(SECURITY_ROUTES.includes(ROUTE_SCAN));
  assert.ok(SECURITY_ROUTES.includes(ROUTE_AUDIT_QUERY));
  assert.ok(SECURITY_ROUTES.includes(ROUTE_KEYRING_ROTATE));
});

test("client sends versioned JSON requests with monotonic ids", async () => {
  const requests: Request[] = [];
  const transport: Transport = async (request) => {
    requests.push(request);
    return jsonResponse(envelope(posture()));
  };
  const client = new SecurityClient({ transport, baseUrl: "local://security" });
  const result = await client.posture();
  assert.equal(result.mode, PrivacyMode.NORMAL);
  assert.equal(requests.length, 1);
  assert.equal(requests[0].headers.get("x-v6-request-id"), "sec-000001");
  assert.equal(requests[0].headers.get("x-v6-version"), API_VERSION);
  await client.posture();
  assert.equal(requests[1].headers.get("x-v6-request-id"), "sec-000002");
  assert.equal(client.requestCount(), 2);
  assert.equal(client.requestsFor(ROUTE_POSTURE).length, 2);
  assert.equal(client.lastRequest(), requests[1]);
  client.reset();
  assert.equal(client.requestCount(), 0);
});

test("client parses scan, audit and rotation envelopes", async () => {
  const transport: Transport = async (request) => {
    const route = new URL(request.url).pathname.replace(/^\//, "");
    if (route === ROUTE_SCAN) {
      return jsonResponse(
        envelope({
          findings: [finding()],
          summary: {
            total: 1,
            by_kind: { api_key: 1 },
            by_confidence: { high: 1 },
            highest: "high",
          },
          redacted_preview: "aws [redacted]",
          text_length: 30,
        }),
      );
    }
    if (route === ROUTE_AUDIT_QUERY) {
      return jsonResponse(
        envelope({
          entries: [],
          digest: {
            count: 0,
            by_kind: {},
            by_severity: {},
            first_sequence: 0,
            last_sequence: 0,
            head: "",
          },
        }),
      );
    }
    return jsonResponse(
      envelope({
        key_id: "dk-000001",
        old_slot: "ks-000001",
        new_slot: "ks-000002",
        generation: 2,
        rewrapped_keys: 1,
        records_untouched: 0,
        audit_sequence: 5,
      }),
    );
  };
  const client = new SecurityClient({ transport, baseUrl: "local://security" });
  const scan = await client.scan(`aws ${AWS_KEY}`);
  assert.equal(scan.summary.total, 1);
  assert.ok(!JSON.stringify(scan).includes(AWS_KEY));
  const audit = await client.audit({ limit: 10 });
  assert.deepEqual(audit.entries, []);
  const rotation = await client.rotateKeyring(
    PASSPHRASE,
    "a brand new passphrase 42!",
  );
  assert.equal(rotation.generation, 2);
});

test("client surfaces structured failures", async () => {
  const locked = new SecurityClient({
    transport: async () =>
      jsonResponse(
        {
          error: {
            code: "privacy_locked",
            message: "Secrets are locked",
            details: { mode: "locked" },
          },
          meta: {},
        },
        403,
      ),
  });
  await assert.rejects(
    () => locked.posture(),
    (error: unknown) =>
      error instanceof SecurityClientError &&
      error.code === "privacy_locked" &&
      error.status === 403 &&
      error.details.mode === "locked",
  );
});

test("client surfaces plain HTTP failures", async () => {
  const broken = new SecurityClient({
    transport: async () => new Response("nope", { status: 500 }),
  });
  await assert.rejects(
    () => broken.posture(),
    (error: unknown) =>
      error instanceof SecurityClientError &&
      error.code === "http_error" &&
      error.status === 500,
  );
});

test("client rejects malformed envelopes", async () => {
  const malformed = new SecurityClient({
    transport: async () => jsonResponse({ data: 1 }),
  });
  await assert.rejects(
    () => malformed.posture(),
    (error: unknown) =>
      error instanceof SecurityClientError && error.code === "invalid_envelope",
  );
});

test("client failure envelopes with an OK status still throw", async () => {
  const sneaky = new SecurityClient({
    transport: async () =>
      jsonResponse({ error: { code: "conflict", message: "Conflict" } }, 200),
  });
  await assert.rejects(
    () => sneaky.posture(),
    (error: unknown) =>
      error instanceof SecurityClientError && error.code === "conflict",
  );
});

test("client mode setter posts the mode and optional proof", async () => {
  let body: Record<string, unknown> = {};
  const client = new SecurityClient({
    transport: async (request) => {
      body = (await request.json()) as Record<string, unknown>;
      return jsonResponse(
        envelope({
          mode: "normal",
          capabilities: ["secret.read"],
          revision: 1,
          reason: "demo",
          since_sequence: 2,
        }),
      );
    },
  });
  const state = await client.setMode(PrivacyMode.NORMAL, {
    reason: "demo",
    proof: PASSPHRASE,
  });
  assert.equal(state.mode, PrivacyMode.NORMAL);
  assert.deepEqual(body, {
    mode: "normal",
    reason: "demo",
    proof: PASSPHRASE,
  });
});

test("client secret and recovery methods post typed bodies", async () => {
  const seen: Array<Record<string, unknown>> = [];
  const client = new SecurityClient({
    transport: async (request) => {
      seen.push((await request.json()) as Record<string, unknown>);
      const route = new URL(request.url).pathname.replace(/^\//, "");
      if (route === "security.secret.seal") {
        return jsonResponse(
          envelope({
            id: "sec-000001",
            name: "api-key",
            key_id: "dk-000001",
            revision: 1,
            created_sequence: 2,
            updated_sequence: 2,
            envelope_fingerprint: "abc",
            size_bytes: 9,
          }),
        );
      }
      if (route === "security.recovery.issue") {
        return jsonResponse(
          envelope({
            count: 1,
            first_sequence: 3,
            last_sequence: 3,
            summaries: [],
            codes: ["ABCD-EFGH-JKLM-NPQR"],
          }),
        );
      }
      return jsonResponse(
        envelope({
          status: "consumed",
          record_id: "rc-000001",
          remaining: 0,
          message: "Consumed",
        }),
      );
    },
  });
  const record = await client.sealSecret(PASSPHRASE, "api-key", AWS_KEY);
  assert.equal(record.id, "sec-000001");
  const issued = await client.issueRecoveryCodes(1);
  assert.equal(issued.codes?.[0], "ABCD-EFGH-JKLM-NPQR");
  const outcome = await client.consumeRecoveryCode("ABCD-EFGH-JKLM-NPQR");
  assert.equal(outcome.status, "consumed");
  assert.deepEqual(seen[0], {
    passphrase: PASSPHRASE,
    name: "api-key",
    value: AWS_KEY,
  });
  assert.deepEqual(seen[1], { count: 1 });
  assert.deepEqual(seen[2], { code: "ABCD-EFGH-JKLM-NPQR" });
});

test("client list and snapshot helpers parse arrays and objects", async () => {
  const client = new SecurityClient({
    transport: async (request) => {
      const route = new URL(request.url).pathname.replace(/^\//, "");
      if (route === "security.secret.list") {
        return jsonResponse(envelope([]));
      }
      if (route === "security.recovery.list") {
        return jsonResponse(envelope([{ id: "rc-000001" }]));
      }
      if (route === "security.snapshot") {
        return jsonResponse(envelope({ version: 1 }));
      }
      if (route === "security.snapshot.restore") {
        return jsonResponse(envelope({ restored: true }));
      }
      if (route === "security.validate") {
        return jsonResponse(envelope({ ok: true }));
      }
      if (route === "security.integrity") {
        return jsonResponse(envelope({ ok: true }));
      }
      if (route === "security.describe") {
        return jsonResponse(envelope({ mode: "normal" }));
      }
      return jsonResponse(envelope({ mode: "normal", capabilities: [] }));
    },
  });
  assert.deepEqual(await client.secrets(), []);
  assert.deepEqual(await client.recovery(), [{ id: "rc-000001" }]);
  assert.deepEqual(await client.snapshot(), { version: 1 });
  assert.deepEqual(await client.restore({ version: 1 }), { restored: true });
  assert.deepEqual(await client.validate(), { ok: true });
  assert.deepEqual(await client.integrity(), { ok: true });
  assert.deepEqual(await client.describe(), { mode: "normal" });
  assert.deepEqual(await client.mode(), { mode: "normal", capabilities: [] });
});

test("secret kind catalogue stays in sync with the enum", () => {
  assert.equal(SECRET_KINDS.length, Object.values(SecretKind).length);
  assert.ok(SECRET_KINDS.includes(SecretKind.HIGH_ENTROPY));
});
