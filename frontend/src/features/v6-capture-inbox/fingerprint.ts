/**
 * Canonical fingerprints that mirror the Python inbox normalizers.
 *
 * A fingerprint is `sha256("<kind>\n<normalized>")`, so two captures that
 * differ only in casing, default ports, query order or indentation collapse to
 * the same identity. Credential secrets are hashed before they enter the
 * normalized string; a fingerprint never embeds a plaintext password.
 */

import { sha256Hex } from "./digest";
import {
  parseCredentialLine,
  parseFlag,
  parseHash,
  parseIp,
  parseUrl,
} from "./parse";
import {
  CaptureKind,
  collapseWhitespace,
  normalizeNewlines,
  parseKind,
  type CaptureItem,
} from "./types";

export interface Fingerprint {
  readonly kind: CaptureKind;
  readonly normalized: string;
  readonly digest: string;
  readonly short: string;
}

const DEFAULT_PORTS: Readonly<Record<string, number>> = {
  http: 80,
  https: 443,
  ftp: 21,
};

export function dedentBlock(text: string): string {
  const lines = text.split("\n");
  const indents = lines
    .filter((line) => line.trim())
    .map((line) => line.length - line.trimStart().length);
  const cut = indents.length ? Math.min(...indents) : 0;
  return lines.map((line) => (line.trim() ? line.slice(cut) : "")).join("\n");
}

export function normalizeUrl(text: string): string {
  const parts = parseUrl(text);
  if (!parts) return collapseWhitespace(text).toLowerCase();
  const scheme = parts.scheme.toLowerCase();
  const host = parts.host.toLowerCase().replace(/\.+$/, "");
  const port =
    parts.port !== null && DEFAULT_PORTS[scheme] === parts.port
      ? null
      : parts.port;
  const authority = port === null ? host : `${host}:${port}`;
  let path = parts.path || "/";
  if (path !== "/" && path.endsWith("/")) {
    path = path.replace(/\/+$/, "") || "/";
  }
  const pairs = [...new URLSearchParams(parts.query).entries()].sort(
    ([leftKey, leftValue], [rightKey, rightValue]) => {
      if (leftKey !== rightKey) return leftKey < rightKey ? -1 : 1;
      return leftValue < rightValue ? -1 : leftValue > rightValue ? 1 : 0;
    },
  );
  const query = new URLSearchParams(pairs).toString();
  let normalized = `${scheme}://${authority}${path}`;
  if (query) normalized += `?${query}`;
  if (parts.fragment) normalized += `#${parts.fragment}`;
  return normalized;
}

export function normalizeFlag(text: string): string {
  const token = parseFlag(text);
  if (!token) return collapseWhitespace(text).toLowerCase();
  return `${token.prefix.toLowerCase()}{${token.body}}`;
}

export function normalizeHash(text: string): string {
  const token = parseHash(text);
  if (!token) return collapseWhitespace(text).toLowerCase();
  return `${token.algorithm}:${token.value}`;
}

export function normalizeIp(text: string): string {
  const token = parseIp(text);
  if (!token) return collapseWhitespace(text).toLowerCase();
  return `v${token.version}:${token.address}`;
}

export function normalizeCode(text: string): string {
  const lines = normalizeNewlines(text)
    .replace(/\t/g, "    ")
    .split("\n")
    .map((line) => line.replace(/\s+$/, ""));
  while (lines.length && !lines[0]) lines.shift();
  while (lines.length && !lines[lines.length - 1]) lines.pop();
  return dedentBlock(lines.join("\n"));
}

export function normalizeCredential(text: string): string {
  const pairs = parseCredentialLine(text);
  if (!pairs.length) {
    return `raw:${sha256Hex(collapseWhitespace(text))}`;
  }
  const pair = pairs[0];
  return `${pair.identity.toLowerCase()}:${sha256Hex(pair.secret)}`;
}

export function normalizeNote(text: string): string {
  return collapseWhitespace(text).toLowerCase();
}

const NORMALIZERS: Readonly<Record<CaptureKind, (text: string) => string>> = {
  [CaptureKind.URL]: normalizeUrl,
  [CaptureKind.FLAG]: normalizeFlag,
  [CaptureKind.HASH]: normalizeHash,
  [CaptureKind.IP]: normalizeIp,
  [CaptureKind.CODE]: normalizeCode,
  [CaptureKind.CREDENTIAL]: normalizeCredential,
  [CaptureKind.NOTE]: normalizeNote,
};

export function normalizeFor(kind: CaptureKind | string, text: string): string {
  if (typeof text !== "string")
    throw new Error("Fingerprint text must be a string");
  if (!text.trim()) throw new Error("Fingerprint text cannot be blank");
  const resolved = typeof kind === "string" ? parseKind(kind) : kind;
  if (!resolved) throw new Error(`Unknown capture kind: ${kind}`);
  return NORMALIZERS[resolved](text);
}

export function fingerprintText(
  kind: CaptureKind | string,
  text: string,
): Fingerprint {
  const resolved = typeof kind === "string" ? parseKind(kind) : kind;
  if (!resolved) throw new Error(`Unknown capture kind: ${kind}`);
  const normalized = normalizeFor(resolved, text);
  const digest = sha256Hex(`${resolved}\n${normalized}`);
  return { kind: resolved, normalized, digest, short: digest.slice(0, 12) };
}

export function fingerprintItem(item: CaptureItem): Fingerprint {
  return fingerprintText(item.kind, item.text);
}

export function fingerprintGroups(
  items: readonly CaptureItem[],
): Record<string, string[]> {
  const groups: Record<string, string[]> = {};
  for (const item of items) {
    const digest = item.fingerprint || fingerprintItem(item).digest;
    (groups[digest] ??= []).push(item.id);
  }
  const sorted: Record<string, string[]> = {};
  for (const key of Object.keys(groups).sort()) sorted[key] = groups[key];
  return sorted;
}
