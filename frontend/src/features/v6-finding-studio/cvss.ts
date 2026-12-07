import {
  CVSS_BANDS,
  CVSS_PRESETS,
  CvssVersion,
  DEFAULT_METRICS,
  Severity,
  severityFromScore,
  type AttackComplexity,
  type AttackVector,
  type BaseMetrics,
  type CiaImpact,
  type CvssDiff,
  type CvssDiffEntry,
  type CvssExplanation,
  type CvssExplanationLine,
  type CvssMetrics,
  type CvssPreset,
  type CvssScore,
  type EnvironmentalMetrics,
  type ExploitCodeMaturity,
  type MetricDefinition,
  type MetricOption,
  type PrivilegesRequired,
  type RemediationLevel,
  type ReportConfidence,
  type Scope,
  type SecurityRequirement,
  type TemporalMetrics,
  type UserInteraction,
} from "./types";

const AV: Record<AttackVector, number> = {
  N: 0.85,
  A: 0.62,
  L: 0.55,
  P: 0.2,
};

const AC: Record<AttackComplexity, number> = {
  L: 0.77,
  H: 0.44,
};

const PR_UNCHANGED: Record<PrivilegesRequired, number> = {
  N: 0.85,
  L: 0.62,
  H: 0.27,
};

const PR_CHANGED: Record<PrivilegesRequired, number> = {
  N: 0.85,
  L: 0.68,
  H: 0.5,
};

const UI: Record<UserInteraction, number> = {
  N: 0.85,
  R: 0.62,
};

const CIA: Record<CiaImpact, number> = {
  N: 0,
  L: 0.22,
  H: 0.56,
};

const E: Record<ExploitCodeMaturity, number> = {
  X: 1,
  U: 0.91,
  P: 0.94,
  F: 0.97,
  H: 1,
};

const RL: Record<RemediationLevel, number> = {
  X: 1,
  U: 0.95,
  W: 0.96,
  T: 0.96,
  O: 0.95,
};

const RC: Record<ReportConfidence, number> = {
  X: 1,
  U: 0.92,
  R: 0.96,
  C: 1,
};

const REQ: Record<SecurityRequirement, number> = {
  X: 1,
  L: 0.5,
  M: 1,
  H: 1.5,
};

const BASE_KEYS = ["AV", "AC", "PR", "UI", "S", "C", "I", "A"] as const;

const TEMPORAL_KEYS = ["E", "RL", "RC"] as const;

const ENVIRONMENTAL_KEYS = [
  "CR",
  "IR",
  "AR",
  "MAV",
  "MAC",
  "MPR",
  "MUI",
  "MS",
  "MC",
  "MI",
  "MA",
] as const;

type VectorKey =
  | (typeof BASE_KEYS)[number]
  | (typeof TEMPORAL_KEYS)[number]
  | (typeof ENVIRONMENTAL_KEYS)[number];

const KEY_TO_METRIC: Record<VectorKey, keyof CvssMetrics> = {
  AV: "attackVector",
  AC: "attackComplexity",
  PR: "privilegesRequired",
  UI: "userInteraction",
  S: "scope",
  C: "confidentiality",
  I: "integrity",
  A: "availability",
  E: "exploitCodeMaturity",
  RL: "remediationLevel",
  RC: "reportConfidence",
  CR: "confidentialityRequirement",
  IR: "integrityRequirement",
  AR: "availabilityRequirement",
  MAV: "modifiedAttackVector",
  MAC: "modifiedAttackComplexity",
  MPR: "modifiedPrivilegesRequired",
  MUI: "modifiedUserInteraction",
  MS: "modifiedScope",
  MC: "modifiedConfidentiality",
  MI: "modifiedIntegrity",
  MA: "modifiedAvailability",
};

const METRIC_TO_KEY: Record<keyof CvssMetrics, VectorKey> = {
  attackVector: "AV",
  attackComplexity: "AC",
  privilegesRequired: "PR",
  userInteraction: "UI",
  scope: "S",
  confidentiality: "C",
  integrity: "I",
  availability: "A",
  exploitCodeMaturity: "E",
  remediationLevel: "RL",
  reportConfidence: "RC",
  confidentialityRequirement: "CR",
  integrityRequirement: "IR",
  availabilityRequirement: "AR",
  modifiedAttackVector: "MAV",
  modifiedAttackComplexity: "MAC",
  modifiedPrivilegesRequired: "MPR",
  modifiedUserInteraction: "MUI",
  modifiedScope: "MS",
  modifiedConfidentiality: "MC",
  modifiedIntegrity: "MI",
  modifiedAvailability: "MA",
};

const VALID_CODES: Record<VectorKey, string[]> = {
  AV: ["N", "A", "L", "P"],
  AC: ["L", "H"],
  PR: ["N", "L", "H"],
  UI: ["N", "R"],
  S: ["U", "C"],
  C: ["N", "L", "H"],
  I: ["N", "L", "H"],
  A: ["N", "L", "H"],
  E: ["X", "U", "P", "F", "H"],
  RL: ["X", "U", "W", "T", "O"],
  RC: ["X", "U", "R", "C"],
  CR: ["X", "L", "M", "H"],
  IR: ["X", "L", "M", "H"],
  AR: ["X", "L", "M", "H"],
  MAV: ["X", "N", "A", "L", "P"],
  MAC: ["X", "L", "H"],
  MPR: ["X", "N", "L", "H"],
  MUI: ["X", "N", "R"],
  MS: ["X", "U", "C"],
  MC: ["X", "N", "L", "H"],
  MI: ["X", "N", "L", "H"],
  MA: ["X", "N", "L", "H"],
};

const OPTIONAL_KEYS = new Set<VectorKey>([
  ...TEMPORAL_KEYS,
  ...ENVIRONMENTAL_KEYS,
]);

function option(
  code: string,
  label: string,
  short: string,
  description: string,
  numeric: number,
): MetricOption {
  return { code, label, short, description, numeric };
}

export const METRIC_DEFINITIONS: MetricDefinition[] = [
  {
    key: "attackVector",
    code: "AV",
    label: "Attack Vector",
    description: "The context by which the vulnerability is exploitable.",
    optional: false,
    options: [
      option(
        "N",
        "Network",
        "N",
        "Exploitable across a network boundary",
        AV.N,
      ),
      option("A", "Adjacent", "A", "Limited to an adjacent network", AV.A),
      option("L", "Local", "L", "Requires local access to the host", AV.L),
      option(
        "P",
        "Physical",
        "P",
        "Requires physical interaction with the device",
        AV.P,
      ),
    ],
  },
  {
    key: "attackComplexity",
    code: "AC",
    label: "Attack Complexity",
    description:
      "Conditions beyond the attacker's control required to exploit.",
    optional: false,
    options: [
      option("L", "Low", "L", "No specialized conditions apply", AC.L),
      option("H", "High", "H", "Requires reconnaissance or timing", AC.H),
    ],
  },
  {
    key: "privilegesRequired",
    code: "PR",
    label: "Privileges Required",
    description: "The level of privileges an attacker must already hold.",
    optional: false,
    options: [
      option("N", "None", "N", "No prior authentication required", 0),
      option("L", "Low", "L", "A basic user account is required", 0),
      option("H", "High", "H", "Administrative access is required", 0),
    ],
  },
  {
    key: "userInteraction",
    code: "UI",
    label: "User Interaction",
    description: "Whether a human user must participate in the attack.",
    optional: false,
    options: [
      option(
        "N",
        "None",
        "N",
        "The attack completes without user action",
        UI.N,
      ),
      option(
        "R",
        "Required",
        "R",
        "A targeted user must perform an action",
        UI.R,
      ),
    ],
  },
  {
    key: "scope",
    code: "S",
    label: "Scope",
    description: "Whether the vulnerability crosses a security authority.",
    optional: false,
    options: [
      option(
        "U",
        "Unchanged",
        "U",
        "Only the vulnerable component is affected",
        1,
      ),
      option("C", "Changed", "C", "Other components are affected", 2),
    ],
  },
  {
    key: "confidentiality",
    code: "C",
    label: "Confidentiality",
    description: "The impact on confidentiality of protected information.",
    optional: false,
    options: [
      option("N", "None", "N", "No confidentiality impact", CIA.N),
      option("L", "Low", "L", "Limited information disclosure", CIA.L),
      option("H", "High", "H", "Total information disclosure", CIA.H),
    ],
  },
  {
    key: "integrity",
    code: "I",
    label: "Integrity",
    description: "The impact on the trustworthiness of protected data.",
    optional: false,
    options: [
      option("N", "None", "N", "No integrity impact", CIA.N),
      option("L", "Low", "L", "Limited data modification", CIA.L),
      option("H", "High", "H", "Total data compromise", CIA.H),
    ],
  },
  {
    key: "availability",
    code: "A",
    label: "Availability",
    description: "The impact on the availability of the affected component.",
    optional: false,
    options: [
      option("N", "None", "N", "No availability impact", CIA.N),
      option("L", "Low", "L", "Degraded performance", CIA.L),
      option("H", "High", "H", "Total denial of service", CIA.H),
    ],
  },
  {
    key: "exploitCodeMaturity",
    code: "E",
    label: "Exploit Code Maturity",
    description:
      "The likelihood that the vulnerability is attacked in practice.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the base score default", E.X),
      option("U", "Unproven", "U", "No working exploit is known", E.U),
      option(
        "P",
        "Proof of Concept",
        "P",
        "A PoC exists but is not reliable",
        E.P,
      ),
      option("F", "Functional", "F", "A working exploit is available", E.F),
      option(
        "H",
        "High",
        "H",
        "Automated exploitation is widely available",
        E.H,
      ),
    ],
  },
  {
    key: "remediationLevel",
    code: "RL",
    label: "Remediation Level",
    description: "The availability of a fix or workaround.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the base score default", RL.X),
      option("U", "Unavailable", "U", "No remediation exists", RL.U),
      option("W", "Workaround", "W", "An unofficial workaround exists", RL.W),
      option("T", "Temporary Fix", "T", "A temporary fix is available", RL.T),
      option("O", "Official Fix", "O", "An official fix is available", RL.O),
    ],
  },
  {
    key: "reportConfidence",
    code: "RC",
    label: "Report Confidence",
    description: "Confidence that the vulnerability report is accurate.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the base score default", RC.X),
      option("U", "Unknown", "U", "Confidence is unknown", RC.U),
      option("R", "Reasonable", "R", "A credible report exists", RC.R),
      option("C", "Confirmed", "C", "The vulnerability is confirmed", RC.C),
    ],
  },
  {
    key: "confidentialityRequirement",
    code: "CR",
    label: "Confidentiality Requirement",
    description: "The importance of confidentiality to the organization.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the neutral default", REQ.X),
      option("L", "Low", "L", "Confidentiality is a minor concern", REQ.L),
      option("M", "Medium", "M", "Confidentiality is important", REQ.M),
      option("H", "High", "H", "Confidentiality is critical", REQ.H),
    ],
  },
  {
    key: "integrityRequirement",
    code: "IR",
    label: "Integrity Requirement",
    description: "The importance of integrity to the organization.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the neutral default", REQ.X),
      option("L", "Low", "L", "Integrity is a minor concern", REQ.L),
      option("M", "Medium", "M", "Integrity is important", REQ.M),
      option("H", "High", "H", "Integrity is critical", REQ.H),
    ],
  },
  {
    key: "availabilityRequirement",
    code: "AR",
    label: "Availability Requirement",
    description: "The importance of availability to the organization.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Use the neutral default", REQ.X),
      option("L", "Low", "L", "Availability is a minor concern", REQ.L),
      option("M", "Medium", "M", "Availability is important", REQ.M),
      option("H", "High", "H", "Availability is critical", REQ.H),
    ],
  },
  {
    key: "modifiedAttackVector",
    code: "MAV",
    label: "Modified Attack Vector",
    description: "An organization-specific override for attack vector.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base attack vector", AV.N),
      option("N", "Network", "N", "Network exploitability applies", AV.N),
      option("A", "Adjacent", "A", "Adjacent network exploitability", AV.A),
      option("L", "Local", "L", "Local exploitability applies", AV.L),
      option("P", "Physical", "P", "Physical exploitability applies", AV.P),
    ],
  },
  {
    key: "modifiedAttackComplexity",
    code: "MAC",
    label: "Modified Attack Complexity",
    description: "An organization-specific override for attack complexity.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base complexity", AC.L),
      option("L", "Low", "L", "Low complexity applies", AC.L),
      option("H", "High", "H", "High complexity applies", AC.H),
    ],
  },
  {
    key: "modifiedPrivilegesRequired",
    code: "MPR",
    label: "Modified Privileges Required",
    description: "An organization-specific override for privileges required.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base privileges", 0),
      option("N", "None", "N", "No privileges required", 0),
      option("L", "Low", "L", "Low privileges required", 0),
      option("H", "High", "H", "High privileges required", 0),
    ],
  },
  {
    key: "modifiedUserInteraction",
    code: "MUI",
    label: "Modified User Interaction",
    description: "An organization-specific override for user interaction.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base interaction", UI.N),
      option("N", "None", "N", "No user interaction required", UI.N),
      option("R", "Required", "R", "User interaction required", UI.R),
    ],
  },
  {
    key: "modifiedScope",
    code: "MS",
    label: "Modified Scope",
    description: "An organization-specific override for scope.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base scope", 1),
      option("U", "Unchanged", "U", "Scope remains unchanged", 1),
      option("C", "Changed", "C", "Scope is changed", 2),
    ],
  },
  {
    key: "modifiedConfidentiality",
    code: "MC",
    label: "Modified Confidentiality",
    description:
      "An organization-specific override for confidentiality impact.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base impact", CIA.N),
      option("N", "None", "N", "No confidentiality impact", CIA.N),
      option("L", "Low", "L", "Limited confidentiality impact", CIA.L),
      option("H", "High", "H", "High confidentiality impact", CIA.H),
    ],
  },
  {
    key: "modifiedIntegrity",
    code: "MI",
    label: "Modified Integrity",
    description: "An organization-specific override for integrity impact.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base impact", CIA.N),
      option("N", "None", "N", "No integrity impact", CIA.N),
      option("L", "Low", "L", "Limited integrity impact", CIA.L),
      option("H", "High", "H", "High integrity impact", CIA.H),
    ],
  },
  {
    key: "modifiedAvailability",
    code: "MA",
    label: "Modified Availability",
    description: "An organization-specific override for availability impact.",
    optional: true,
    options: [
      option("X", "Not Defined", "X", "Inherit the base impact", CIA.N),
      option("N", "None", "N", "No availability impact", CIA.N),
      option("L", "Low", "L", "Limited availability impact", CIA.L),
      option("H", "High", "H", "High availability impact", CIA.H),
    ],
  },
];

const DEFINITION_BY_KEY = new Map<keyof CvssMetrics, MetricDefinition>();
for (const definition of METRIC_DEFINITIONS) {
  DEFINITION_BY_KEY.set(definition.key, definition);
}

export function roundUp(input: number): number {
  const intInput = Math.round(input * 100000);
  if (intInput % 10000 === 0) return intInput / 100000;
  return (Math.floor(intInput / 10000) + 1) / 10;
}

function clamp(value: number, min: number, max: number): number {
  if (!Number.isFinite(value)) return min;
  return Math.min(max, Math.max(min, value));
}

export function clampScore(value: number): number {
  return clamp(value, 0, 10);
}

export function emptyMetrics(): CvssMetrics {
  return { ...DEFAULT_METRICS };
}

export function defaultVector(version: CvssVersion = CvssVersion.V31): string {
  return `CVSS:${version}/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N`;
}

export function metricDefinition(
  key: keyof CvssMetrics,
): MetricDefinition | null {
  return DEFINITION_BY_KEY.get(key) ?? null;
}

export function metricOptions(key: keyof CvssMetrics): MetricOption[] {
  const definition = definitionFor(key);
  return definition ? definition.options : [];
}

export function metricOption(
  key: keyof CvssMetrics,
  code: string,
): MetricOption | null {
  const options = metricOptions(key);
  return options.find((item) => item.code === code) ?? null;
}

function definitionFor(key: keyof CvssMetrics): MetricDefinition {
  const definition = DEFINITION_BY_KEY.get(key);
  if (!definition) {
    return {
      key,
      code: METRIC_TO_KEY[key],
      label: String(key),
      description: "",
      options: [],
      optional: true,
    };
  }
  return definition;
}

export function metricLabel(key: keyof CvssMetrics): string {
  return definitionFor(key).label;
}

export function metricCode(key: keyof CvssMetrics): string {
  return METRIC_TO_KEY[key];
}

export function isOptionalMetric(key: keyof CvssMetrics): boolean {
  return OPTIONAL_KEYS.has(METRIC_TO_KEY[key]);
}

export function baseMetricKeys(): Array<keyof CvssMetrics> {
  return BASE_KEYS.map((key) => KEY_TO_METRIC[key]);
}

export function temporalMetricKeys(): Array<keyof CvssMetrics> {
  return TEMPORAL_KEYS.map((key) => KEY_TO_METRIC[key]);
}

export function environmentalMetricKeys(): Array<keyof CvssMetrics> {
  return ENVIRONMENTAL_KEYS.map((key) => KEY_TO_METRIC[key]);
}

export function applyMetric(
  metrics: CvssMetrics,
  key: keyof CvssMetrics,
  code: string,
): CvssMetrics {
  const normalized = code.toUpperCase();
  const valid = VALID_CODES[METRIC_TO_KEY[key]];
  if (!valid.includes(normalized)) return { ...metrics };
  return { ...metrics, [key]: normalized } as CvssMetrics;
}

export function isValidMetricCode(
  key: keyof CvssMetrics,
  code: string,
): boolean {
  return VALID_CODES[METRIC_TO_KEY[key]].includes(code.toUpperCase());
}

export function normalizeVector(vector: string): string {
  const trimmed = vector.trim().toUpperCase().replace(/\s+/g, "");
  if (!trimmed) return "";
  const parts = trimmed.split("/").filter(Boolean);
  if (parts[0] === "CVSS:3.1" || parts[0] === "CVSS:3.0") {
    return parts.join("/");
  }
  return `CVSS:3.1/${parts.join("/")}`;
}

export function extractVersion(vector: string): CvssVersion {
  const normalized = vector.trim().toUpperCase();
  if (normalized.startsWith("CVSS:3.0")) return CvssVersion.V30;
  return CvssVersion.V31;
}

export interface VectorParseResult {
  version: CvssVersion;
  metrics: CvssMetrics;
  errors: string[];
  provided: VectorKey[];
}

export function parseVectorParts(vector: string): VectorParseResult {
  const errors: string[] = [];
  const metrics = emptyMetrics();
  const provided: VectorKey[] = [];
  const raw = vector.trim();
  if (!raw) {
    errors.push("Vector is empty");
    return { version: CvssVersion.V31, metrics, errors, provided };
  }
  const parts = raw.toUpperCase().split("/").filter(Boolean);
  let version = CvssVersion.V31;
  let start = 0;
  if (parts[0] === "CVSS:3.1") {
    version = CvssVersion.V31;
    start = 1;
  } else if (parts[0] === "CVSS:3.0") {
    version = CvssVersion.V30;
    start = 1;
  } else if (parts[0].startsWith("CVSS:")) {
    errors.push(`Unsupported CVSS version ${parts[0]}`);
    start = 1;
  }
  const seen = new Set<VectorKey>();
  for (let index = start; index < parts.length; index += 1) {
    const token = parts[index];
    const colon = token.indexOf(":");
    if (colon <= 0) {
      errors.push(`Malformed metric token ${token}`);
      continue;
    }
    const key = token.slice(0, colon) as VectorKey;
    const code = token.slice(colon + 1);
    if (!(key in KEY_TO_METRIC)) {
      errors.push(`Unknown metric ${key}`);
      continue;
    }
    if (!VALID_CODES[key].includes(code)) {
      errors.push(`Invalid value ${code} for ${key}`);
      continue;
    }
    if (seen.has(key)) {
      errors.push(`Duplicate metric ${key}`);
      continue;
    }
    seen.add(key);
    provided.push(key);
    const metricKey = KEY_TO_METRIC[key];
    (metrics as unknown as Record<string, string>)[metricKey] = code;
  }
  for (const key of BASE_KEYS) {
    if (!seen.has(key)) {
      errors.push(`Missing required metric ${key}`);
    }
  }
  if (version === CvssVersion.V30) {
    for (const key of ENVIRONMENTAL_KEYS) {
      if (seen.has(key)) {
        errors.push(`${key} requires CVSS 3.1`);
      }
    }
  }
  return { version, metrics, errors, provided };
}

function clampRequirement(value: SecurityRequirement): number {
  return REQ[value];
}

function normalizedBase(metrics: CvssMetrics): BaseMetrics {
  return {
    attackVector: metrics.attackVector,
    attackComplexity: metrics.attackComplexity,
    privilegesRequired: metrics.privilegesRequired,
    userInteraction: metrics.userInteraction,
    scope: metrics.scope,
    confidentiality: metrics.confidentiality,
    integrity: metrics.integrity,
    availability: metrics.availability,
  };
}

function impactSubScore(base: BaseMetrics): number {
  return (
    1 -
    (1 - CIA[base.confidentiality]) *
      (1 - CIA[base.integrity]) *
      (1 - CIA[base.availability])
  );
}

function impactValue(iss: number, scope: Scope): number {
  if (scope === "U") return 6.42 * iss;
  return 7.52 * (iss - 0.029) - 3.25 * Math.pow(iss - 0.02, 15);
}

function exploitability(base: BaseMetrics): number {
  const pr = base.scope === "C" ? PR_CHANGED : PR_UNCHANGED;
  return (
    8.22 *
    AV[base.attackVector] *
    AC[base.attackComplexity] *
    pr[base.privilegesRequired] *
    UI[base.userInteraction]
  );
}

function baseScoreOf(base: BaseMetrics): number {
  const iss = impactSubScore(base);
  const impact = impactValue(iss, base.scope);
  const exploit = exploitability(base);
  if (impact <= 0) return 0;
  if (base.scope === "U") return roundUp(Math.min(impact + exploit, 10));
  return roundUp(Math.min(1.08 * (impact + exploit), 10));
}

function resolveImpact(value: CiaImpact, modified: CiaImpact | "X"): CiaImpact {
  return modified === "X" ? value : modified;
}

function resolveCode<T extends string>(value: T, modified: T | "X"): T {
  return modified === "X" ? value : (modified as T);
}

function modifiedBase(metrics: CvssMetrics): BaseMetrics {
  const base = normalizedBase(metrics);
  return {
    attackVector: resolveCode(base.attackVector, metrics.modifiedAttackVector),
    attackComplexity: resolveCode(
      base.attackComplexity,
      metrics.modifiedAttackComplexity,
    ),
    privilegesRequired: resolveCode(
      base.privilegesRequired,
      metrics.modifiedPrivilegesRequired,
    ),
    userInteraction: resolveCode(
      base.userInteraction,
      metrics.modifiedUserInteraction,
    ),
    scope: resolveCode(base.scope, metrics.modifiedScope),
    confidentiality: resolveImpact(
      base.confidentiality,
      metrics.modifiedConfidentiality,
    ),
    integrity: resolveImpact(base.integrity, metrics.modifiedIntegrity),
    availability: resolveImpact(
      base.availability,
      metrics.modifiedAvailability,
    ),
  };
}

function modifiedImpactSubScore(metrics: CvssMetrics): number {
  const base = modifiedBase(metrics);
  const conf =
    CIA[base.confidentiality] *
    clampRequirement(metrics.confidentialityRequirement);
  const integ =
    CIA[base.integrity] * clampRequirement(metrics.integrityRequirement);
  const avail =
    CIA[base.availability] * clampRequirement(metrics.availabilityRequirement);
  return Math.min(1 - (1 - conf) * (1 - integ) * (1 - avail), 0.915);
}

function modifiedImpactValue(metrics: CvssMetrics): number {
  const iss = modifiedImpactSubScore(metrics);
  const scope = modifiedBase(metrics).scope;
  if (scope === "U") return 6.42 * iss;
  return 7.52 * (iss - 0.029) - 3.25 * Math.pow(iss - 0.02, 15);
}

function temporalScoreOf(base: number, metrics: CvssMetrics): number {
  return roundUp(
    base *
      E[metrics.exploitCodeMaturity] *
      RL[metrics.remediationLevel] *
      RC[metrics.reportConfidence],
  );
}

function environmentalScoreOf(
  metrics: CvssMetrics,
  version: CvssVersion,
): number {
  const modified = modifiedBase(metrics);
  if (version === CvssVersion.V30) {
    const base = baseScoreOf(modified);
    return roundUp(
      base *
        E[metrics.exploitCodeMaturity] *
        RL[metrics.remediationLevel] *
        RC[metrics.reportConfidence],
    );
  }
  const impact = modifiedImpactValue(metrics);
  const exploit = exploitability(modified);
  if (impact <= 0) return 0;
  const combined =
    modified.scope === "U"
      ? roundUp(Math.min(impact + exploit, 10))
      : roundUp(Math.min(1.08 * (impact + exploit), 10));
  return roundUp(
    combined *
      E[metrics.exploitCodeMaturity] *
      RL[metrics.remediationLevel] *
      RC[metrics.reportConfidence],
  );
}

export function buildVector(
  metrics: CvssMetrics,
  version: CvssVersion = CvssVersion.V31,
): string {
  const parts = [`CVSS:${version}`];
  for (const key of BASE_KEYS) {
    parts.push(
      `${key}:${(metrics as unknown as Record<string, string>)[KEY_TO_METRIC[key]]}`,
    );
  }
  for (const key of TEMPORAL_KEYS) {
    const code = (metrics as unknown as Record<string, string>)[
      KEY_TO_METRIC[key]
    ];
    if (code !== "X") parts.push(`${key}:${code}`);
  }
  if (version === CvssVersion.V31) {
    for (const key of ENVIRONMENTAL_KEYS) {
      const code = (metrics as unknown as Record<string, string>)[
        KEY_TO_METRIC[key]
      ];
      if (code !== "X") parts.push(`${key}:${code}`);
    }
  }
  return parts.join("/");
}

export function scoreMetrics(
  metrics: CvssMetrics,
  version: CvssVersion = CvssVersion.V31,
): CvssScore {
  const base = normalizedBase(metrics);
  const baseScore = baseScoreOf(base);
  const temporalScore = temporalScoreOf(baseScore, metrics);
  const environmentalScore = environmentalScoreOf(metrics, version);
  const errors = validateMetrics(metrics, version);
  return {
    vector: buildVector(metrics, version),
    version,
    valid: errors.length === 0,
    errors,
    baseScore,
    temporalScore,
    environmentalScore,
    severity: severityFromScore(baseScore),
    metrics: { ...metrics },
  };
}

export function validateMetrics(
  metrics: CvssMetrics,
  version: CvssVersion = CvssVersion.V31,
): string[] {
  const errors: string[] = [];
  for (const definition of METRIC_DEFINITIONS) {
    const code = (metrics as unknown as Record<string, string>)[definition.key];
    if (!VALID_CODES[definition.code as VectorKey].includes(code)) {
      errors.push(`${definition.code} has invalid value ${code}`);
    }
    if (
      version === CvssVersion.V30 &&
      ENVIRONMENTAL_KEYS.includes(
        definition.code as (typeof ENVIRONMENTAL_KEYS)[number],
      )
    ) {
      if (code !== "X") errors.push(`${definition.code} requires CVSS 3.1`);
    }
  }
  return errors;
}

export function parseVector(vector: string): CvssScore {
  const parsed = parseVectorParts(vector);
  const score = scoreMetrics(parsed.metrics, parsed.version);
  return {
    ...score,
    vector:
      normalizeVector(vector) || buildVector(parsed.metrics, parsed.version),
    valid: parsed.errors.length === 0,
    errors: parsed.errors.length > 0 ? parsed.errors : score.errors,
  };
}

export function parseScore(vector: string): CvssScore {
  return parseVector(vector);
}

export function emptyScore(version: CvssVersion = CvssVersion.V31): CvssScore {
  return scoreMetrics(emptyMetrics(), version);
}

export function scoreFromInput(input: {
  vector?: string;
  metrics?: Partial<CvssMetrics>;
  version?: CvssVersion;
}): CvssScore {
  if (input.vector && input.vector.trim()) {
    return parseVector(input.vector);
  }
  const version = input.version ?? CvssVersion.V31;
  const metrics = { ...emptyMetrics(), ...(input.metrics ?? {}) };
  return scoreMetrics(metrics, version);
}

export function updateScore(
  score: CvssScore,
  key: keyof CvssMetrics,
  code: string,
): CvssScore {
  const next = applyMetric(score.metrics, key, code);
  return scoreMetrics(next, score.version);
}

export function resetMetric(
  score: CvssScore,
  key: keyof CvssMetrics,
): CvssScore {
  const definition = metricDefinition(key);
  if (!definition || !definition.optional) return score;
  const next = { ...score.metrics, [key]: "X" } as CvssMetrics;
  return scoreMetrics(next, score.version);
}

export function severityBand(score: number): {
  label: string;
  severity: Severity;
} {
  const value = clampScore(score);
  const band = CVSS_BANDS.find(
    (item) => value >= item.min && value <= item.max,
  );
  if (!band) return { label: "None", severity: Severity.Info };
  return { label: band.label, severity: band.severity };
}

export function baseScoreOfMetrics(metrics: CvssMetrics): number {
  return baseScoreOf(normalizedBase(metrics));
}

export function temporalScoreOfMetrics(metrics: CvssMetrics): number {
  return temporalScoreOf(baseScoreOfMetrics(metrics), metrics);
}

export function environmentalScoreOfMetrics(
  metrics: CvssMetrics,
  version: CvssVersion = CvssVersion.V31,
): number {
  return environmentalScoreOf(metrics, version);
}

function metricContribution(
  key: keyof CvssMetrics,
  metrics: CvssMetrics,
): string {
  const definition = metricDefinition(key);
  if (!definition) return "";
  const code = (metrics as unknown as Record<string, string>)[key];
  const selected = definition.options.find((item) => item.code === code);
  const label = selected ? selected.label : code;
  if (!isOptionalMetric(key)) {
    return `${label} (${code}) feeds the base equation`;
  }
  if (code === "X") return "Not defined, inherits the base score";
  return `${label} (${code}) adjusts the temporal or environmental score`;
}

export function explainScore(score: CvssScore): CvssExplanation {
  const lines: CvssExplanationLine[] = [];
  for (const definition of METRIC_DEFINITIONS) {
    const code = (score.metrics as unknown as Record<string, string>)[
      definition.key
    ];
    const selected = definition.options.find((item) => item.code === code);
    lines.push({
      metric: definition.key,
      code,
      label: definition.label,
      value: selected ? selected.label : code,
      contribution: metricContribution(definition.key, score.metrics),
    });
  }
  const notes: string[] = [];
  const base = normalizedBase(score.metrics);
  const iss = impactSubScore(base);
  notes.push(`Impact sub-score evaluates to ${iss.toFixed(4)}`);
  notes.push(`Exploitability evaluates to ${exploitability(base).toFixed(4)}`);
  if (base.scope === "C") {
    notes.push("Scope is changed, so the base score uses the 1.08 multiplier");
  }
  if (score.metrics.exploitCodeMaturity !== "X") {
    notes.push(
      `Temporal score applies exploit maturity ${score.metrics.exploitCodeMaturity}`,
    );
  }
  if (score.environmentalScore !== score.temporalScore) {
    notes.push(
      "Environmental overrides are present and adjust the final score",
    );
  }
  return {
    vector: score.vector,
    version: score.version,
    baseScore: score.baseScore,
    temporalScore: score.temporalScore,
    environmentalScore: score.environmentalScore,
    severity: score.severity,
    lines,
    notes,
  };
}

export function explainVector(vector: string): CvssExplanation {
  return explainScore(parseVector(vector));
}

export function diffScores(before: CvssScore, after: CvssScore): CvssDiff {
  const entries: CvssDiffEntry[] = [];
  let changed = false;
  for (const definition of METRIC_DEFINITIONS) {
    const first = (before.metrics as unknown as Record<string, string>)[
      definition.key
    ];
    const second = (after.metrics as unknown as Record<string, string>)[
      definition.key
    ];
    const isChanged = first !== second;
    if (isChanged) changed = true;
    entries.push({
      metric: definition.key,
      before: first,
      after: second,
      changed: isChanged,
    });
  }
  return {
    changed,
    baseDelta: roundUp(Math.abs(after.baseScore - before.baseScore) * 10) / 10,
    temporalDelta:
      roundUp(Math.abs(after.temporalScore - before.temporalScore) * 10) / 10,
    environmentalDelta:
      roundUp(
        Math.abs(after.environmentalScore - before.environmentalScore) * 10,
      ) / 10,
    entries,
  };
}

export function findPreset(key: string): CvssPreset | null {
  return CVSS_PRESETS.find((item) => item.key === key) ?? null;
}

export function presetVector(key: string): string {
  const preset = findPreset(key);
  return preset ? preset.vector : defaultVector();
}

export function presetScore(key: string): CvssScore {
  return parseVector(presetVector(key));
}

export function vectorSummary(vector: string): string {
  const score = parseVector(vector);
  const band = severityBand(score.baseScore);
  return `${score.baseScore.toFixed(1)} ${band.label} ${score.vector}`;
}

export function formatScore(value: number): string {
  if (!Number.isFinite(value)) return "0.0";
  return clampScore(value).toFixed(1);
}

export function scoreRangeLabel(value: number): string {
  const band = severityBand(value);
  return `${band.label} (${formatScore(value)})`;
}

export function isZeroImpact(score: CvssScore): boolean {
  return (
    score.metrics.confidentiality === "N" &&
    score.metrics.integrity === "N" &&
    score.metrics.availability === "N"
  );
}

export function requiresUserAction(score: CvssScore): boolean {
  return score.metrics.userInteraction === "R";
}

export function isNetworkReachable(score: CvssScore): boolean {
  return (
    score.metrics.attackVector === "N" || score.metrics.attackVector === "A"
  );
}

export function riskNarrative(score: CvssScore): string {
  const band = severityBand(score.baseScore);
  const reach = isNetworkReachable(score)
    ? "remotely reachable"
    : "locally constrained";
  const auth =
    score.metrics.privilegesRequired === "N"
      ? "unauthenticated"
      : "authenticated";
  const impact = isZeroImpact(score)
    ? "no direct CIA impact"
    : "direct confidentiality, integrity, or availability impact";
  return `${band.label} severity, ${reach}, ${auth}, ${impact}`;
}

export function mergeEnvironmental(
  base: CvssMetrics,
  overrides: Partial<EnvironmentalMetrics>,
): CvssMetrics {
  return { ...base, ...overrides };
}

export function mergeTemporal(
  base: CvssMetrics,
  overrides: Partial<TemporalMetrics>,
): CvssMetrics {
  return { ...base, ...overrides };
}

export function baseOnly(metrics: CvssMetrics): CvssMetrics {
  return {
    ...metrics,
    exploitCodeMaturity: "X",
    remediationLevel: "X",
    reportConfidence: "X",
    confidentialityRequirement: "X",
    integrityRequirement: "X",
    availabilityRequirement: "X",
    modifiedAttackVector: "X",
    modifiedAttackComplexity: "X",
    modifiedPrivilegesRequired: "X",
    modifiedUserInteraction: "X",
    modifiedScope: "X",
    modifiedConfidentiality: "X",
    modifiedIntegrity: "X",
    modifiedAvailability: "X",
  };
}

export function temporalApplied(metrics: CvssMetrics): boolean {
  return (
    metrics.exploitCodeMaturity !== "X" ||
    metrics.remediationLevel !== "X" ||
    metrics.reportConfidence !== "X"
  );
}

export function environmentalApplied(metrics: CvssMetrics): boolean {
  return ENVIRONMENTAL_KEYS.some(
    (key) =>
      (metrics as unknown as Record<string, string>)[KEY_TO_METRIC[key]] !==
      "X",
  );
}

export function parseErrorSummary(errors: string[]): string {
  if (errors.length === 0) return "Vector is valid";
  if (errors.length === 1) return errors[0];
  return `${errors[0]} (+${errors.length - 1} more)`;
}

export function coerceVersion(value: string | null | undefined): CvssVersion {
  if (!value) return CvssVersion.V31;
  return value.trim().endsWith("3.0") ? CvssVersion.V30 : CvssVersion.V31;
}
