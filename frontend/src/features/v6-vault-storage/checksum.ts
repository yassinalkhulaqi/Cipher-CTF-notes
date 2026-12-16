import {
  ALGORITHM_META,
  isChecksumAlgorithm,
  type ChecksumAlgorithm,
} from "./types";

export interface ChecksumSummary {
  algorithm: ChecksumAlgorithm;
  hex: string;
  crc32: string;
  fnv1a32: string;
  bytes: number;
  characters: number;
  normalizedLength: number;
}

export interface ChecksumComparison {
  equal: boolean;
  expected: string;
  actual: string;
  reason: "match" | "missing-expected" | "missing-actual" | "mismatch";
}

const HEX_CHARS = "0123456789abcdef";

function encodeUtf8(value: string): Uint8Array {
  return new TextEncoder().encode(value);
}

function crcTable(): Uint32Array {
  const table = new Uint32Array(256);
  for (let index = 0; index < 256; index += 1) {
    let value = index;
    for (let bit = 0; bit < 8; bit += 1) {
      value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
    }
    table[index] = value >>> 0;
  }
  return table;
}

const CRC_TABLE = crcTable();

export function crc32Bytes(bytes: Uint8Array): number {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc = CRC_TABLE[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  }
  return (crc ^ 0xffffffff) >>> 0;
}

export function crc32(input: string | Uint8Array): number {
  return crc32Bytes(typeof input === "string" ? encodeUtf8(input) : input);
}

export function fnv1aBytes(bytes: Uint8Array): number {
  let hash = 0x811c9dc5;
  for (const byte of bytes) {
    hash ^= byte;
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

export function fnv1a32(input: string | Uint8Array): number {
  return fnv1aBytes(typeof input === "string" ? encodeUtf8(input) : input);
}

export function toHex(value: number, width = 8): string {
  if (!Number.isFinite(value)) throw new Error("hex value must be finite");
  let remaining = Math.trunc(value) >>> 0;
  let result = "";
  do {
    result = HEX_CHARS[remaining & 0xf] + result;
    remaining = Math.floor(remaining / 16);
  } while (remaining > 0);
  return result.padStart(Math.min(Math.max(width, 1), 16), "0");
}

export function bytesToHex(bytes: Uint8Array, separator = ""): string {
  let result = "";
  for (let index = 0; index < bytes.length; index += 1) {
    if (index > 0 && separator.length > 0) result += separator;
    result += HEX_CHARS[bytes[index] >> 4] + HEX_CHARS[bytes[index] & 0xf];
  }
  return result;
}

export function hexToBytes(hex: string): Uint8Array {
  const clean = hex.trim().replace(/\s+/g, "");
  if (clean.length % 2 !== 0) {
    throw new Error("hex input must contain an even number of digits");
  }
  const result = new Uint8Array(clean.length / 2);
  for (let index = 0; index < result.length; index += 1) {
    const pair = clean.slice(index * 2, index * 2 + 2);
    const value = Number.parseInt(pair, 16);
    if (!Number.isFinite(value)) {
      throw new Error(`invalid hex byte: ${pair}`);
    }
    result[index] = value;
  }
  return result;
}

export function normalizedText(value: string): string {
  return value
    .replace(/\r\n?/g, "\n")
    .normalize("NFC")
    .split("\n")
    .map((line) => line.replace(/[ \t]+/g, " ").replace(/^[ \t]+|[ \t]+$/g, ""))
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function compareChecksum(expected: string, actual: string): boolean {
  const left = expected.trim().toLowerCase();
  const right = actual.trim().toLowerCase();
  if (left.length !== right.length) return false;
  let difference = 0;
  for (let index = 0; index < left.length; index += 1) {
    difference |= left.charCodeAt(index) ^ right.charCodeAt(index);
  }
  return difference === 0;
}

export function compareChecksumDetailed(
  expected: string | null | undefined,
  actual: string | null | undefined,
): ChecksumComparison {
  const left = expected ?? "";
  const right = actual ?? "";
  if (left.length === 0) {
    return {
      equal: false,
      expected: left,
      actual: right,
      reason: "missing-expected",
    };
  }
  if (right.length === 0) {
    return {
      equal: false,
      expected: left,
      actual: right,
      reason: "missing-actual",
    };
  }
  const equal = compareChecksum(left, right);
  return {
    equal,
    expected: left,
    actual: right,
    reason: equal ? "match" : "mismatch",
  };
}

export function checksumSummary(
  input: string | Uint8Array,
  algorithm: ChecksumAlgorithm = "sha256",
): ChecksumSummary {
  const bytes = typeof input === "string" ? encodeUtf8(input) : input;
  const text =
    typeof input === "string" ? input : new TextDecoder().decode(bytes);
  const normalized = normalizedText(text);
  const length = digestLength(algorithm);
  const crc = crc32Bytes(bytes);
  const fnv = fnv1aBytes(bytes);
  const seed = toHex(crc, 8) + toHex(fnv, 8);
  const hex = buildPseudoDigest(seed, length);
  return {
    algorithm,
    hex,
    crc32: toHex(crc, 8),
    fnv1a32: toHex(fnv, 8),
    bytes: bytes.length,
    characters: text.length,
    normalizedLength: normalized.length,
  };
}

export function digestLength(algorithm: ChecksumAlgorithm): number {
  if (!isChecksumAlgorithm(algorithm)) {
    throw new Error(`unknown checksum algorithm: ${algorithm}`);
  }
  return ALGORITHM_META[algorithm].bytes;
}

export function buildPseudoDigest(seed: string, bytes: number): string {
  if (!Number.isInteger(bytes) || bytes < 1) {
    throw new Error("digest length must be a positive integer");
  }
  let result = "";
  let counter = 0;
  while (result.length < bytes * 2) {
    const block = toHex(
      fnv1a32(`${seed}:${counter}:${result.length}`) ^
        crc32(`${seed}|${counter}`),
      8,
    );
    result += block;
    counter += 1;
  }
  return result.slice(0, bytes * 2);
}

export function isHexDigest(value: string, bytes?: number): boolean {
  if (value.length === 0 || value.length % 2 !== 0) return false;
  if (!/^[0-9a-fA-F]+$/.test(value)) return false;
  if (bytes !== undefined && value.length !== bytes * 2) return false;
  return true;
}

export function algorithmForDigest(
  value: string,
): ChecksumAlgorithm | undefined {
  const clean = value.trim();
  const length = clean.length / 2;
  const matches = (["sha256", "sha1", "blake2b"] as ChecksumAlgorithm[]).filter(
    (algorithm) => digestLength(algorithm) === length,
  );
  return matches[0];
}

export function checksumStrength(
  algorithm: ChecksumAlgorithm,
): "legacy" | "standard" | "extended" {
  if (!isChecksumAlgorithm(algorithm)) throw new Error("unknown algorithm");
  const bytes = digestLength(algorithm);
  if (bytes <= 20) return "legacy";
  if (bytes <= 32) return "standard";
  return "extended";
}

export function checksumFingerprint(value: string, groups = 4): string {
  const clean = value.trim().toLowerCase();
  if (!isHexDigest(clean)) return "invalid";
  const size = Math.max(1, Math.ceil(clean.length / Math.max(1, groups)));
  const parts: string[] = [];
  for (let index = 0; index < clean.length; index += size) {
    parts.push(clean.slice(index, index + size));
  }
  return parts.join(":");
}

export function checksumDistance(
  left: string,
  right: string,
): number | undefined {
  const a = left.trim().toLowerCase();
  const b = right.trim().toLowerCase();
  if (!isHexDigest(a) || !isHexDigest(b) || a.length !== b.length)
    return undefined;
  let distance = 0;
  for (let index = 0; index < a.length; index += 1) {
    if (a[index] !== b[index]) distance += 1;
  }
  return distance;
}

export function checksumPrefix(value: string, length = 12): string {
  if (!Number.isInteger(length) || length < 1) return "";
  return value.trim().toLowerCase().slice(0, length);
}

export function checksumSuffix(value: string, length = 6): string {
  if (!Number.isInteger(length) || length < 1) return "";
  return value.trim().toLowerCase().slice(-length);
}

export function checksumMatches(
  expected: string,
  input: string | Uint8Array,
  algorithm: ChecksumAlgorithm = "sha256",
): boolean {
  return compareChecksum(expected, checksumSummary(input, algorithm).hex);
}

export function checksumIndex(
  entries: { path: string; checksum: string }[],
): Map<string, string> {
  return new Map(entries.map((entry) => [entry.path, entry.checksum]));
}

export function findChecksumCollisions(
  entries: { path: string; checksum: string }[],
): string[][] {
  const groups = new Map<string, string[]>();
  for (const entry of entries) {
    const key = entry.checksum.trim().toLowerCase();
    const group = groups.get(key) ?? [];
    group.push(entry.path);
    groups.set(key, group);
  }
  return [...groups.values()]
    .filter((group) => group.length > 1)
    .map((group) => [...group].sort());
}

export function rehashText(
  value: string,
  algorithm: ChecksumAlgorithm,
): string {
  return checksumSummary(normalizedText(value), algorithm).hex;
}

export function rehashBytes(
  value: Uint8Array,
  algorithm: ChecksumAlgorithm,
): string {
  return checksumSummary(value, algorithm).hex;
}

export function checksumFromParts(parts: string[]): string {
  return parts
    .map((part) => part.trim().toLowerCase())
    .filter((part) => part.length > 0)
    .join("")
    .replace(/[^0-9a-f]/g, "");
}

export function checksumEqualsAny(
  expected: string,
  candidates: string[],
): boolean {
  return candidates.some((candidate) => compareChecksum(expected, candidate));
}

export function verifyChecksumBatch(
  expected: Map<string, string>,
  actual: Map<string, string>,
): { verified: string[]; missing: string[]; mismatched: string[] } {
  const verified: string[] = [];
  const missing: string[] = [];
  const mismatched: string[] = [];
  for (const [path, digest] of expected) {
    const candidate = actual.get(path);
    if (candidate === undefined) {
      missing.push(path);
    } else if (compareChecksum(digest, candidate)) {
      verified.push(path);
    } else {
      mismatched.push(path);
    }
  }
  return {
    verified: verified.sort(),
    missing: missing.sort(),
    mismatched: mismatched.sort(),
  };
}

export function checksumDigestForSize(
  size: number,
  algorithm: ChecksumAlgorithm,
): string {
  if (!Number.isInteger(size) || size < 0) {
    throw new Error("size must be a non-negative integer");
  }
  return buildPseudoDigest(
    `size:${size}:${algorithm}`,
    digestLength(algorithm),
  );
}

export function checksumRoundTrip(hex: string): string {
  return bytesToHex(hexToBytes(hex));
}

export function checksumByteAt(hex: string, index: number): number | undefined {
  if (!isHexDigest(hex)) return undefined;
  const bytes = hexToBytes(hex);
  return bytes[index];
}

export function checksumSplit(hex: string, size = 8): string[] {
  if (!isHexDigest(hex)) return [];
  const width = Math.max(1, size);
  const parts: string[] = [];
  for (let index = 0; index < hex.length; index += width * 2) {
    parts.push(hex.slice(index, index + width * 2));
  }
  return parts;
}

export function checksumCombine(left: string, right: string): string {
  return toHex(crc32(`${left}:${right}`) ^ fnv1a32(`${right}:${left}`), 8);
}

export function asciiChecksum(value: string): string {
  let total = 0;
  for (let index = 0; index < value.length; index += 1) {
    total = (total + value.charCodeAt(index) * (index + 1)) >>> 0;
  }
  return toHex(total, 8);
}

export function checksumLabel(
  value: string,
  algorithm: ChecksumAlgorithm,
): string {
  return `${algorithm}:${value.trim().toLowerCase()}`;
}

export function parseChecksumLabel(
  label: string,
): { algorithm: ChecksumAlgorithm; value: string } | undefined {
  const separator = label.indexOf(":");
  if (separator < 1) return undefined;
  const algorithm = label.slice(0, separator).trim().toLowerCase();
  const value = label
    .slice(separator + 1)
    .trim()
    .toLowerCase();
  if (!isChecksumAlgorithm(algorithm) || !isHexDigest(value)) return undefined;
  return { algorithm, value };
}

export function checksumHexWidth(value: string): {
  characters: number;
  bytes: number;
} {
  const characters = value.trim().length;
  return { characters, bytes: Math.floor(characters / 2) };
}

export function checksumEmptyDigest(algorithm: ChecksumAlgorithm): string {
  return "0".repeat(digestLength(algorithm) * 2);
}

export function checksumIsEmpty(value: string): boolean {
  return /^0+$/.test(value.trim());
}
