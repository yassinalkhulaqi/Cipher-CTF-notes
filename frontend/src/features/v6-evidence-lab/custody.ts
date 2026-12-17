import { sha256Hex } from "./digest";
import {
  ACTION_LABELS,
  GENESIS_CHAIN,
  canonicalJson,
  coerceCustodyAction,
  type CustodyAction,
  type CustodyEvent,
  type CustodyVerification,
} from "./types";

export interface CustodyInput {
  readonly actor: string;
  readonly action: CustodyAction | string;
  readonly digest: string;
  readonly note?: string;
}

export function custodyPayload(
  event: Pick<
    CustodyEvent,
    "sequence" | "actor" | "action" | "digest" | "note" | "previous"
  >,
): Record<string, unknown> {
  return {
    sequence: event.sequence,
    actor: event.actor,
    action: event.action,
    digest: event.digest,
    note: event.note,
    previous: event.previous,
  };
}

export function expectedChain(
  event: Pick<
    CustodyEvent,
    "sequence" | "actor" | "action" | "digest" | "note" | "previous"
  >,
): string {
  return sha256Hex(canonicalJson(custodyPayload(event)));
}

export function nextSequence(events: readonly CustodyEvent[]): number {
  return events.length === 0 ? 1 : events[events.length - 1].sequence + 1;
}

export function custodyHead(events: readonly CustodyEvent[]): string {
  return events.length === 0 ? GENESIS_CHAIN : events[events.length - 1].chain;
}

export function makeCustodyEvent(
  input: CustodyInput & {
    readonly sequence?: number;
    readonly previous?: string;
  },
): CustodyEvent {
  const draft = {
    sequence: input.sequence ?? 1,
    actor: input.actor.trim(),
    action: coerceCustodyAction(input.action),
    digest: input.digest.trim().toLowerCase(),
    note: input.note ?? "",
    previous: input.previous ?? GENESIS_CHAIN,
  };
  return { ...draft, chain: expectedChain(draft) };
}

export function appendCustody(
  events: readonly CustodyEvent[],
  input: CustodyInput,
): readonly CustodyEvent[] {
  const event = makeCustodyEvent({
    ...input,
    sequence: nextSequence(events),
    previous: custodyHead(events),
  });
  return [...events, event];
}

export function verifyCustody(
  events: readonly CustodyEvent[],
): CustodyVerification {
  let previous = GENESIS_CHAIN;
  let checked = 0;
  for (let index = 0; index < events.length; index += 1) {
    const event = events[index];
    if (event.sequence !== index + 1) {
      return {
        ok: false,
        checked,
        brokenAt: event.sequence,
        reason: `Unexpected sequence ${event.sequence} at position ${index + 1}`,
        head: previous,
      };
    }
    if (event.previous !== previous) {
      return {
        ok: false,
        checked,
        brokenAt: event.sequence,
        reason: "Previous link does not match the prior chain digest",
        head: previous,
      };
    }
    if (event.chain !== expectedChain(event)) {
      return {
        ok: false,
        checked,
        brokenAt: event.sequence,
        reason: "Chain digest does not match the event content",
        head: previous,
      };
    }
    previous = event.chain;
    checked += 1;
  }
  return { ok: true, checked, brokenAt: null, reason: "", head: previous };
}

export interface CustodyGroup {
  readonly action: CustodyAction;
  readonly label: string;
  readonly events: readonly CustodyEvent[];
}

export function groupCustody(
  events: readonly CustodyEvent[],
): readonly CustodyGroup[] {
  const groups = new Map<CustodyAction, CustodyEvent[]>();
  for (const event of events) {
    const bucket = groups.get(event.action);
    if (bucket) bucket.push(event);
    else groups.set(event.action, [event]);
  }
  return [...groups.entries()].map(([action, entries]) => ({
    action,
    label: ACTION_LABELS[action],
    events: entries,
  }));
}

export interface TimelineSummary {
  readonly count: number;
  readonly actors: readonly string[];
  readonly lastAction: CustodyAction | null;
  readonly verified: boolean;
}

export function timelineSummary(
  events: readonly CustodyEvent[],
): TimelineSummary {
  const actors = [...new Set(events.map((event) => event.actor))];
  return {
    count: events.length,
    actors,
    lastAction: events.length === 0 ? null : events[events.length - 1].action,
    verified: verifyCustody(events).ok,
  };
}

export function eventsByActor(
  events: readonly CustodyEvent[],
  actor: string,
): readonly CustodyEvent[] {
  const needle = actor.trim().toLowerCase();
  return events.filter((event) => event.actor.toLowerCase() === needle);
}

export function latestDigest(events: readonly CustodyEvent[]): string {
  return events.length === 0 ? "" : events[events.length - 1].digest;
}
