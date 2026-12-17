import {
  AdapterCapability,
  CapabilityDecision,
  ConsentDecision,
  ConsentRecord,
  GrantRecord,
  describeCapabilities,
  parseCapability,
  parseConsentDecision,
  sequenceId,
  sortCapabilities,
} from "./types";

export interface BrokerState {
  consents: ConsentRecord[];
  grants: Record<string, GrantRecord>;
  sequence: number;
  consentSequence: number;
  grantSequence: number;
}

export class BrokerError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "BrokerError";
    this.code = code;
  }
}

export function emptyBrokerState(): BrokerState {
  return {
    consents: [],
    grants: {},
    sequence: 0,
    consentSequence: 0,
    grantSequence: 0,
  };
}

function nextSequence(state: BrokerState): number {
  return state.sequence + 1;
}

function grantKey(adapterId: string, capability: AdapterCapability): string {
  return `${adapterId}:${capability}`;
}

function latestConsent(
  state: BrokerState,
  adapterId: string,
  capability?: AdapterCapability,
): ConsentRecord | null {
  for (let index = state.consents.length - 1; index >= 0; index -= 1) {
    const entry = state.consents[index];
    if (entry.adapterId !== adapterId) continue;
    if (capability !== undefined && !entry.capabilities.includes(capability)) {
      continue;
    }
    return entry;
  }
  return null;
}

function assertLeastPrivilege(
  adapterId: string,
  capabilities: readonly AdapterCapability[],
  declared: readonly AdapterCapability[],
): void {
  const extra = capabilities.filter((entry) => !declared.includes(entry));
  if (extra.length > 0) {
    throw new BrokerError(
      "capability_denied",
      `Adapter ${adapterId} did not request: ${describeCapabilities(extra)}`,
    );
  }
}

export interface ConsentOutcome {
  state: BrokerState;
  record: ConsentRecord;
  grants: GrantRecord[];
}

export function recordConsent(
  state: BrokerState,
  adapterId: string,
  capabilities: readonly (AdapterCapability | string)[],
  declared: readonly AdapterCapability[],
  decision: ConsentDecision | string = ConsentDecision.GRANTED,
  reason = "",
): { state: BrokerState; record: ConsentRecord } {
  const parsed = sortCapabilities(
    capabilities.map((entry) => parseCapability(entry)),
  );
  if (parsed.length === 0) {
    throw new BrokerError(
      "invalid_request",
      "Consent must cover at least one capability",
    );
  }
  assertLeastPrivilege(adapterId, parsed, declared);
  const resolved = parseConsentDecision(decision);
  const consentSequence = state.consentSequence + 1;
  const sequence = nextSequence(state);
  const record: ConsentRecord = {
    consentId: sequenceId("consent", consentSequence),
    adapterId,
    capabilities: parsed,
    decision: resolved,
    reason,
    sequence,
    revision: 1,
  };
  return {
    state: {
      ...state,
      consents: [...state.consents, record],
      consentSequence,
      sequence,
    },
    record,
  };
}

export function grantCapability(
  state: BrokerState,
  adapterId: string,
  capability: AdapterCapability | string,
  declared: readonly AdapterCapability[],
  consentId = "",
): { state: BrokerState; grant: GrantRecord } {
  const parsed = parseCapability(capability);
  assertLeastPrivilege(adapterId, [parsed], declared);
  const consent =
    consentId === ""
      ? latestConsent(state, adapterId, parsed)
      : (state.consents.find((entry) => entry.consentId === consentId) ?? null);
  if (
    consent === null ||
    !consent.capabilities.includes(parsed) ||
    consent.decision !== ConsentDecision.GRANTED
  ) {
    throw new BrokerError(
      "consent_required",
      `Explicit consent is required before granting ${parsed} to ${adapterId}`,
    );
  }
  const key = grantKey(adapterId, parsed);
  const previous = state.grants[key];
  const grantSequence = state.grantSequence + 1;
  const sequence = nextSequence(state);
  const grant: GrantRecord = {
    adapterId,
    capability: parsed,
    granted: true,
    consentId: consent.consentId,
    sequence,
    revision: previous === undefined ? 1 : previous.revision + 1,
  };
  return {
    state: {
      ...state,
      grants: { ...state.grants, [key]: grant },
      grantSequence,
      sequence,
    },
    grant,
  };
}

export function applyConsent(
  state: BrokerState,
  adapterId: string,
  capabilities: readonly (AdapterCapability | string)[],
  declared: readonly AdapterCapability[],
  decision: ConsentDecision | string = ConsentDecision.GRANTED,
  reason = "",
): ConsentOutcome {
  const recorded = recordConsent(
    state,
    adapterId,
    capabilities,
    declared,
    decision,
    reason,
  );
  let next = recorded.state;
  const grants: GrantRecord[] = [];
  for (const capability of recorded.record.capabilities) {
    if (recorded.record.decision === ConsentDecision.GRANTED) {
      const granted = grantCapability(
        next,
        adapterId,
        capability,
        declared,
        recorded.record.consentId,
      );
      next = granted.state;
      grants.push(granted.grant);
    } else if (next.grants[grantKey(adapterId, capability)] !== undefined) {
      const revoked = revokeCapability(next, adapterId, capability, reason);
      next = revoked.state;
      if (revoked.revoked !== null) grants.push(revoked.revoked);
    }
  }
  return { state: next, record: recorded.record, grants };
}

export function revokeCapability(
  state: BrokerState,
  adapterId: string,
  capability: AdapterCapability | string,
  _reason = "",
): { state: BrokerState; revoked: GrantRecord | null } {
  const parsed = parseCapability(capability);
  const key = grantKey(adapterId, parsed);
  const existing = state.grants[key];
  if (existing === undefined || !existing.granted) {
    return { state, revoked: null };
  }
  const grants = { ...state.grants };
  delete grants[key];
  const sequence = nextSequence(state);
  const revoked: GrantRecord = {
    ...existing,
    granted: false,
    sequence,
    revision: existing.revision + 1,
  };
  return {
    state: { ...state, grants, sequence },
    revoked: { ...revoked, granted: false },
  };
}

export function revokeAll(
  state: BrokerState,
  adapterId: string,
  reason = "",
): { state: BrokerState; revoked: AdapterCapability[] } {
  let next = state;
  const revoked: AdapterCapability[] = [];
  for (const entry of Object.values(state.grants)) {
    if (entry.adapterId !== adapterId || !entry.granted) continue;
    const result = revokeCapability(next, adapterId, entry.capability, reason);
    next = result.state;
    if (result.revoked !== null) revoked.push(entry.capability);
  }
  return { state: next, revoked: sortCapabilities(revoked) };
}

export function checkCapability(
  state: BrokerState,
  adapterId: string,
  capability: AdapterCapability | string,
  installed = true,
): CapabilityDecision {
  const parsed = parseCapability(capability);
  if (!installed) {
    return {
      adapterId,
      capability: parsed,
      allowed: false,
      reason: "Adapter is not installed",
      consentId: "",
    };
  }
  const grant = state.grants[grantKey(adapterId, parsed)];
  if (grant === undefined || !grant.granted) {
    return {
      adapterId,
      capability: parsed,
      allowed: false,
      reason: "No active grant",
      consentId: "",
    };
  }
  const latest = latestConsent(state, adapterId, parsed);
  if (latest === null || latest.decision !== ConsentDecision.GRANTED) {
    return {
      adapterId,
      capability: parsed,
      allowed: false,
      reason: "Consent is no longer granted",
      consentId: "",
    };
  }
  return {
    adapterId,
    capability: parsed,
    allowed: true,
    reason: "Granted",
    consentId: latest.consentId,
  };
}

export function checkCapabilities(
  state: BrokerState,
  adapterId: string,
  capabilities: readonly (AdapterCapability | string)[],
  installed = true,
): CapabilityDecision[] {
  return capabilities.map((entry) =>
    checkCapability(state, adapterId, entry, installed),
  );
}

export function grantedCapabilities(
  state: BrokerState,
  adapterId: string,
): AdapterCapability[] {
  const values = Object.values(state.grants)
    .filter(
      (entry) =>
        entry.adapterId === adapterId &&
        entry.granted &&
        checkCapability(state, adapterId, entry.capability).allowed,
    )
    .map((entry) => entry.capability);
  return sortCapabilities(values);
}

export function pendingCapabilities(
  state: BrokerState,
  adapterId: string,
  declared: readonly AdapterCapability[],
): AdapterCapability[] {
  const granted = grantedCapabilities(state, adapterId);
  return sortCapabilities(declared.filter((entry) => !granted.includes(entry)));
}

export function consentsFor(
  state: BrokerState,
  adapterId?: string,
): ConsentRecord[] {
  return adapterId === undefined
    ? [...state.consents]
    : state.consents.filter((entry) => entry.adapterId === adapterId);
}

export function grantsFor(
  state: BrokerState,
  adapterId?: string,
): GrantRecord[] {
  return Object.values(state.grants)
    .filter((entry) => adapterId === undefined || entry.adapterId === adapterId)
    .sort((left, right) => left.sequence - right.sequence);
}

export interface BrokerSummary {
  adapterId: string;
  requested: AdapterCapability[];
  granted: AdapterCapability[];
  pending: AdapterCapability[];
  requiresConsent: boolean;
  latestConsent: ConsentRecord | null;
}

export function brokerSummary(
  state: BrokerState,
  adapterId: string,
  declared: readonly AdapterCapability[],
): BrokerSummary {
  return {
    adapterId,
    requested: sortCapabilities(declared),
    granted: grantedCapabilities(state, adapterId),
    pending: pendingCapabilities(state, adapterId, declared),
    requiresConsent: declared.some(
      (entry) =>
        entry === AdapterCapability.WRITE || entry === AdapterCapability.IMPORT,
    ),
    latestConsent: latestConsent(state, adapterId),
  };
}

export function deniedCapabilities(
  state: BrokerState,
  adapterId: string,
  required: readonly AdapterCapability[],
  installed = true,
): CapabilityDecision[] {
  return checkCapabilities(state, adapterId, required, installed).filter(
    (entry) => !entry.allowed,
  );
}

export function hasCapability(
  state: BrokerState,
  adapterId: string,
  capability: AdapterCapability | string,
): boolean {
  return checkCapability(state, adapterId, capability).allowed;
}

export function latestConsentFor(
  state: BrokerState,
  adapterId: string,
): ConsentRecord | null {
  return latestConsent(state, adapterId);
}

export function consentCounts(
  state: BrokerState,
): Record<ConsentDecision, number> {
  const counts: Record<ConsentDecision, number> = {
    granted: 0,
    denied: 0,
    revoked: 0,
  };
  for (const entry of state.consents) counts[entry.decision] += 1;
  return counts;
}

export function restoreBrokerState(raw: unknown): BrokerState {
  if (typeof raw !== "object" || raw === null) return emptyBrokerState();
  const record = raw as Record<string, unknown>;
  const consents = Array.isArray(record.consents)
    ? record.consents.map((entry) => {
        const item = entry as Record<string, unknown>;
        return {
          consentId: String(item.consent_id ?? item.consentId ?? ""),
          adapterId: String(item.adapter_id ?? item.adapterId ?? ""),
          capabilities: (Array.isArray(item.capabilities)
            ? item.capabilities
            : []
          ).map((value) => parseCapability(value)),
          decision: parseConsentDecision(item.decision),
          reason: String(item.reason ?? ""),
          sequence: Number(item.sequence ?? 0),
          revision: Number(item.revision ?? 1),
        } satisfies ConsentRecord;
      })
    : [];
  const grants: Record<string, GrantRecord> = {};
  if (Array.isArray(record.grants)) {
    for (const entry of record.grants) {
      const item = entry as Record<string, unknown>;
      const grant: GrantRecord = {
        adapterId: String(item.adapter_id ?? item.adapterId ?? ""),
        capability: parseCapability(item.capability),
        granted: item.granted === true,
        consentId: String(item.consent_id ?? item.consentId ?? ""),
        sequence: Number(item.sequence ?? 0),
        revision: Number(item.revision ?? 1),
      };
      grants[grantKey(grant.adapterId, grant.capability)] = grant;
    }
  }
  return {
    consents,
    grants,
    sequence: Number(record.sequence ?? 0),
    consentSequence: Number(
      record.consent_sequence ?? record.consentSequence ?? 0,
    ),
    grantSequence: Number(record.grant_sequence ?? record.grantSequence ?? 0),
  };
}

export function brokerSnapshot(state: BrokerState): Record<string, unknown> {
  return {
    consents: state.consents.map((entry) => ({
      consent_id: entry.consentId,
      adapter_id: entry.adapterId,
      capabilities: [...entry.capabilities],
      decision: entry.decision,
      reason: entry.reason,
      sequence: entry.sequence,
      revision: entry.revision,
    })),
    grants: grantsFor(state).map((entry) => ({
      adapter_id: entry.adapterId,
      capability: entry.capability,
      granted: entry.granted,
      consent_id: entry.consentId,
      sequence: entry.sequence,
      revision: entry.revision,
    })),
    sequence: state.sequence,
    consent_sequence: state.consentSequence,
    grant_sequence: state.grantSequence,
  };
}
