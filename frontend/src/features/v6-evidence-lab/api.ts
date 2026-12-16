import {
  diffBundles,
  makeBundle,
  makeBundleItem,
  manifestDigest,
} from "./bundles";
import { appendCustody, verifyCustody as verifyCustodyChain } from "./custody";
import { sha256Hex } from "./digest";
import { entropyReport } from "./entropy";
import { hexRows, type HexOptions } from "./hex";
import { matchSignature } from "./magic";
import { redactText, findSecrets } from "./redaction";
import { extractStrings, type StringOptions } from "./strings";
import {
  KIND_LABELS,
  clamp,
  type ApiFailure,
  type ApiMeta,
  type ApiResult,
  type ApiSuccess,
  type BundleDiff,
  type BundleItem,
  type CustodyAction,
  type CustodyEvent,
  type CustodyVerification,
  type DigestSet,
  type EntropyReport,
  type EvidenceBundle,
  type EvidenceKind,
  type HexDump,
  type InspectionResult,
  type JsonRecord,
  type RedactionHit,
  type SignatureMatch,
  type StringHit,
} from "./types";

export interface LabSeed {
  readonly name: string;
  readonly bytes: Uint8Array;
}

export interface ItemSummary {
  readonly name: string;
  readonly size: number;
  readonly kind: EvidenceKind;
  readonly sha256: string;
}

export interface CustodyLogPayload {
  readonly events: readonly CustodyEvent[];
  readonly size: number;
  readonly head: string;
  readonly verification: CustodyVerification;
}

export interface BundleSummary {
  readonly name: string;
  readonly items: readonly BundleItem[];
  readonly manifestDigest: string;
}

export interface DiffPayload {
  readonly before: { readonly name: string; readonly manifestDigest: string };
  readonly after: { readonly name: string; readonly manifestDigest: string };
  readonly diff: BundleDiff;
}

export interface PreviewPayload {
  readonly text: string;
  readonly redacted: boolean;
  readonly hits: readonly RedactionHit[];
}

export const API_ROUTES = [
  "evidence.inspect",
  "evidence.hexdump",
  "evidence.strings",
  "evidence.entropy",
  "evidence.digest",
  "evidence.sniff",
  "evidence.preview",
  "custody.append",
  "custody.log",
  "custody.verify",
  "bundle.build",
  "bundle.list",
  "bundle.diff",
] as const;

export type ApiRoute = (typeof API_ROUTES)[number];

export function makeMeta(requestId: string, route: string): ApiMeta {
  return { requestId, route, version: "v6" };
}

export function success<T>(data: T, meta: ApiMeta): ApiSuccess<T> {
  return { data, meta };
}

export function failure(
  error: { code: string; message: string; details?: readonly string[] },
  meta: ApiMeta,
): ApiFailure {
  return {
    error: {
      code: error.code,
      message: error.message,
      details: error.details ?? [],
    },
    meta,
  };
}

export function isApiSuccess<T>(result: ApiResult<T>): result is ApiSuccess<T> {
  return "data" in result;
}

export function isApiFailure<T>(result: ApiResult<T>): result is ApiFailure {
  return "error" in result;
}

export function describeEnvelope(result: ApiResult<unknown>): string {
  const meta = result.meta;
  if (isApiFailure(result)) {
    const details = result.error.details.length
      ? ` (${result.error.details.join("; ")})`
      : "";
    return `${meta.requestId} ${meta.route} failed: ${result.error.code} - ${result.error.message}${details}`;
  }
  return `${meta.requestId} ${meta.route} ok`;
}

export function dataOr<T>(result: ApiResult<T>, fallback: T): T {
  return isApiSuccess(result) ? result.data : fallback;
}

export class LocalEvidenceClient {
  private readonly items = new Map<string, Uint8Array>();
  private custody: CustodyEvent[] = [];
  private readonly bundles = new Map<string, EvidenceBundle>();
  private tick = 0;

  constructor(seeds: readonly LabSeed[] = []) {
    for (const seed of seeds) this.registerItem(seed.name, seed.bytes);
  }

  registerItem(name: string, bytes: Uint8Array): void {
    const trimmed = name.trim();
    if (!trimmed) throw new Error("Evidence name cannot be blank");
    this.items.set(trimmed, bytes);
  }

  item(name: string): Uint8Array | undefined {
    return this.items.get(name);
  }

  itemNames(): readonly string[] {
    return [...this.items.keys()].sort();
  }

  private require(name: string): Uint8Array {
    const bytes = this.items.get(name);
    if (!bytes) throw new Error(`Unknown evidence item: ${name}`);
    return bytes;
  }

  private meta(route: string): ApiMeta {
    this.tick += 1;
    return makeMeta(`req-${this.tick.toString().padStart(6, "0")}`, route);
  }

  private ok<T>(route: string, data: T): ApiSuccess<T> {
    return success(data, this.meta(route));
  }

  private fail(
    route: string,
    code: string,
    message: string,
    details: readonly string[] = [],
  ): ApiFailure {
    return failure({ code, message, details }, this.meta(route));
  }

  request(route: string, payload: JsonRecord = {}): ApiResult<unknown> {
    const name = typeof payload.name === "string" ? payload.name : "";
    switch (route) {
      case "evidence.inspect":
        return this.inspect(name);
      case "evidence.hexdump":
        return this.hexdump(name, {
          offset: typeof payload.offset === "number" ? payload.offset : 0,
          length: typeof payload.length === "number" ? payload.length : null,
          width: typeof payload.width === "number" ? payload.width : undefined,
        });
      case "evidence.strings":
        return this.strings(name, {
          minLength:
            typeof payload.minLength === "number"
              ? payload.minLength
              : undefined,
        });
      case "evidence.entropy":
        return this.entropy(
          name,
          typeof payload.windowSize === "number"
            ? payload.windowSize
            : undefined,
        );
      case "evidence.digest":
        return this.digest(name);
      case "evidence.sniff":
        return this.sniff(name);
      case "evidence.preview":
        return this.preview(
          name,
          typeof payload.limit === "number" ? payload.limit : undefined,
        );
      case "custody.append":
        return this.appendCustody(
          typeof payload.actor === "string" ? payload.actor : "",
          typeof payload.action === "string" ? payload.action : "inspected",
          typeof payload.digest === "string" ? payload.digest : "",
          typeof payload.note === "string" ? payload.note : "",
        );
      case "custody.log":
        return this.custodyLog();
      case "custody.verify":
        return this.verifyCustody();
      case "bundle.build":
        return this.buildBundle(
          name,
          Array.isArray(payload.itemNames) ? payload.itemNames.map(String) : [],
        );
      case "bundle.list":
        return this.listBundles();
      case "bundle.diff":
        return this.diffBundles(
          String(payload.before ?? ""),
          String(payload.after ?? ""),
        );
      default:
        return this.fail(
          route || "unknown",
          "unknown_route",
          `Unknown route: ${route}`,
        );
    }
  }

  inspect(name: string): ApiResult<InspectionResult> {
    const route = "evidence.inspect";
    try {
      const bytes = this.require(name);
      const signature = matchSignature(bytes, name);
      const dump = hexRows(bytes, { width: 16 });
      const previewText = redactText(
        [...bytes.slice(0, 256)]
          .map((value) =>
            value >= 32 && value <= 126
              ? String.fromCharCode(value)
              : "\\x" + value.toString(16).padStart(2, "0"),
          )
          .join(""),
      );
      return this.ok(route, {
        name,
        size: bytes.length,
        kind: signature.kind,
        signature,
        digest: this.digestSet(bytes),
        entropy: entropyReport(bytes),
        strings: extractStrings(bytes),
        dump,
        preview: previewText,
        redactions: findSecrets(previewText),
      });
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  hexdump(name: string, options: HexOptions = {}): ApiResult<HexDump> {
    const route = "evidence.hexdump";
    try {
      return this.ok(route, hexRows(this.require(name), options));
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  strings(
    name: string,
    options: StringOptions = {},
  ): ApiResult<{
    readonly count: number;
    readonly strings: readonly StringHit[];
  }> {
    const route = "evidence.strings";
    try {
      const hits = extractStrings(this.require(name), options);
      return this.ok(route, { count: hits.length, strings: hits });
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  entropy(name: string, windowSize?: number): ApiResult<EntropyReport> {
    const route = "evidence.entropy";
    try {
      return this.ok(route, entropyReport(this.require(name), windowSize));
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  digest(name: string): ApiResult<DigestSet> {
    const route = "evidence.digest";
    try {
      return this.ok(route, this.digestSet(this.require(name)));
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  sniff(name: string): ApiResult<SignatureMatch> {
    const route = "evidence.sniff";
    try {
      return this.ok(route, matchSignature(this.require(name), name));
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  preview(name: string, limit?: number): ApiResult<PreviewPayload> {
    const route = "evidence.preview";
    try {
      const bytes = this.require(name).slice(0, clamp(limit ?? 256, 1, 4096));
      const text = redactText(
        [...bytes]
          .map((value) =>
            value >= 32 && value <= 126 ? String.fromCharCode(value) : ".",
          )
          .join(""),
      );
      return this.ok(route, { text, redacted: true, hits: findSecrets(text) });
    } catch (error) {
      return this.fail(route, "invalid_value", messageOf(error));
    }
  }

  appendCustody(
    actor: string,
    action: CustodyAction | string,
    digest: string,
    note = "",
  ): ApiResult<CustodyEvent> {
    const route = "custody.append";
    if (!actor.trim()) {
      return this.fail(route, "invalid_value", "Actor cannot be blank");
    }
    if (!/^[0-9a-f]{64}$/.test(digest)) {
      return this.fail(
        route,
        "invalid_digest",
        "Digest must be 64 lowercase hex characters",
      );
    }
    this.custody = [
      ...appendCustody(this.custody, { actor, action, digest, note }),
    ];
    const event = this.custody[this.custody.length - 1];
    return this.ok(route, event);
  }

  custodyLog(): ApiResult<CustodyLogPayload> {
    const route = "custody.log";
    return this.ok(route, {
      events: this.custody,
      size: this.custody.length,
      head: this.custody.length
        ? this.custody[this.custody.length - 1].chain
        : "0".repeat(64),
      verification: verifyCustodyChain(this.custody),
    });
  }

  verifyCustody(
    events: readonly CustodyEvent[] = this.custody,
  ): ApiResult<CustodyVerification> {
    return this.ok("custody.verify", verifyCustodyChain(events));
  }

  buildBundle(
    name: string,
    itemNames: readonly string[],
  ): ApiResult<BundleSummary> {
    const route = "bundle.build";
    try {
      const items = itemNames.map((itemName) => {
        const bytes = this.require(itemName);
        return makeBundleItem({
          name: itemName,
          digest: sha256Hex(bytes),
          size: bytes.length,
          kind: matchSignature(bytes, itemName).kind,
        });
      });
      const bundle = makeBundle(name, items);
      this.bundles.set(bundle.name, bundle);
      return this.ok(route, {
        name: bundle.name,
        items: bundle.items,
        manifestDigest: manifestDigest(bundle),
      });
    } catch (error) {
      return this.fail(route, "invalid_bundle", messageOf(error));
    }
  }

  listBundles(): ApiResult<{
    readonly count: number;
    readonly bundles: readonly BundleSummary[];
  }> {
    const summaries = [...this.bundles.values()]
      .sort((left, right) => left.name.localeCompare(right.name))
      .map((bundle) => ({
        name: bundle.name,
        items: bundle.items,
        manifestDigest: manifestDigest(bundle),
      }));
    return this.ok("bundle.list", {
      count: summaries.length,
      bundles: summaries,
    });
  }

  bundle(name: string): EvidenceBundle | undefined {
    return this.bundles.get(name);
  }

  diffBundles(before: string, after: string): ApiResult<DiffPayload> {
    const route = "bundle.diff";
    const left = this.bundles.get(before);
    const right = this.bundles.get(after);
    if (!left) return this.fail(route, "not_found", `Not found: ${before}`);
    if (!right) return this.fail(route, "not_found", `Not found: ${after}`);
    return this.ok(route, {
      before: { name: left.name, manifestDigest: manifestDigest(left) },
      after: { name: right.name, manifestDigest: manifestDigest(right) },
      diff: diffBundles(left, right),
    });
  }

  itemsSummary(): readonly ItemSummary[] {
    return this.itemNames().map((name) => {
      const bytes = this.require(name);
      const signature = matchSignature(bytes, name);
      return {
        name,
        size: bytes.length,
        kind: signature.kind,
        sha256: sha256Hex(bytes),
      };
    });
  }

  describeItem(name: string): string {
    const bytes = this.item(name);
    if (!bytes) return `${name}: missing`;
    const signature = matchSignature(bytes, name);
    return `${name}: ${KIND_LABELS[signature.kind]} (${bytes.length} bytes)`;
  }

  private digestSet(bytes: Uint8Array): DigestSet {
    return { sha256: sha256Hex(bytes), size: bytes.length };
  }
}

function messageOf(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
