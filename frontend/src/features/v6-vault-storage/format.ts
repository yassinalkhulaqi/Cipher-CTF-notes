import {
  ALGORITHM_META,
  CODEC_META,
  KIND_META,
  SEVERITY_META,
  SNAPSHOT_KIND_META,
  TIER_META,
  isChecksumAlgorithm,
  isCompressionCodec,
  isDocumentKind,
  isSeverity,
  isSnapshotKind,
  isStorageTier,
  type ChecksumAlgorithm,
  type CompressionCodec,
  type DocumentKind,
  type QuotaUsage,
  type Severity,
  type SnapshotKind,
  type StorageTier,
} from "./types";

export interface ByteFormatOptions {
  binary?: boolean;
  precision?: number;
  space?: boolean;
}

const DECIMAL_UNITS = ["B", "kB", "MB", "GB", "TB", "PB"] as const;
const BINARY_UNITS = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"] as const;

export function formatBytes(
  value: number,
  options: ByteFormatOptions = {},
): string {
  if (!Number.isFinite(value)) return "—";
  if (value < 0) return `-${formatBytes(Math.abs(value), options)}`;
  const binary = options.binary ?? false;
  const precision = options.precision ?? (value < 1024 ? 0 : 1);
  const base = binary ? 1024 : 1000;
  const units = binary ? BINARY_UNITS : DECIMAL_UNITS;
  if (value < base)
    return `${value}${options.space === false ? "" : " "}${units[0]}`;
  let scaled = value;
  let index = 0;
  while (scaled >= base && index < units.length - 1) {
    scaled /= base;
    index += 1;
  }
  const rounded = scaled.toFixed(Math.min(Math.max(precision, 0), 3));
  const trimmed = rounded.includes(".")
    ? rounded.replace(/\.?0+$/, "")
    : rounded;
  return `${trimmed}${options.space === false ? "" : " "}${units[index]}`;
}

export function formatCount(value: number, locale = "en-US"): string {
  if (!Number.isFinite(value)) return "—";
  return Math.trunc(value).toLocaleString(locale);
}

export function formatCompactCount(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const absolute = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (absolute < 1000) return `${sign}${absolute}`;
  if (absolute < 1_000_000) return `${sign}${(absolute / 1000).toFixed(1)}k`;
  if (absolute < 1_000_000_000)
    return `${sign}${(absolute / 1_000_000).toFixed(1)}M`;
  return `${sign}${(absolute / 1_000_000_000).toFixed(1)}B`;
}

export function formatPercent(
  value: number,
  total: number,
  precision = 0,
): string {
  if (total <= 0 || !Number.isFinite(value) || !Number.isFinite(total)) {
    return "—";
  }
  const ratio = (value / total) * 100;
  const clamped = Math.min(Math.max(ratio, 0), 100);
  return `${clamped.toFixed(Math.min(Math.max(precision, 0), 3))}%`;
}

export function shortChecksum(
  checksum: string,
  prefixLength = 8,
  suffixLength = 4,
): string {
  if (checksum.length === 0) return "—";
  const prefix = Math.max(0, Math.min(prefixLength, checksum.length));
  const suffix = Math.max(0, Math.min(suffixLength, checksum.length - prefix));
  if (prefix + suffix >= checksum.length) return checksum;
  return `${checksum.slice(0, prefix)}…${checksum.slice(checksum.length - suffix)}`;
}

export function formatTick(tick: number, referenceTick = 0): string {
  if (!Number.isInteger(tick) || tick < 0) return "—";
  const delta = Math.max(0, referenceTick - tick);
  if (delta === 0) return "now";
  if (delta < 10) return `${delta} tick${delta === 1 ? "" : "s"} ago`;
  if (delta < 1000) return `${Math.floor(delta / 10) * 10} ticks ago`;
  if (delta < 1_000_000) return `${formatCompactCount(delta)} ticks ago`;
  return `tick ${formatCount(tick)}`;
}

export function formatAgeTicks(age: number): string {
  if (!Number.isInteger(age) || age < 0) return "—";
  if (age === 0) return "fresh";
  if (age < 10) return "recent";
  if (age < 100) return "settled";
  if (age < 1000) return "aged";
  return "archival";
}

export function formatQuota(usage: QuotaUsage, binary = true): string {
  const ratio = usage.maxBytes > 0 ? usage.usedBytes / usage.maxBytes : 0;
  return `${formatBytes(usage.usedBytes, { binary })} / ${formatBytes(usage.maxBytes, { binary })} (${formatPercent(usage.usedBytes, usage.maxBytes)}) ${formatBytes(Math.max(0, usage.maxBytes - usage.usedBytes), { binary })} free · ratio ${ratio.toFixed(2)}`;
}

export function truncateText(value: string, maxLength = 80): string {
  if (maxLength < 1) return "";
  if (value.length <= maxLength) return value;
  if (maxLength === 1) return "…";
  return `${value.slice(0, maxLength - 1)}…`;
}

export function pluralize(
  count: number,
  singular: string,
  plural = `${singular}s`,
): string {
  return `${formatCount(count)} ${count === 1 ? singular : plural}`;
}

export function formatRatio(
  numerator: number,
  denominator: number,
  precision = 2,
): string {
  if (!Number.isFinite(numerator) || !Number.isFinite(denominator)) return "—";
  if (denominator === 0) return numerator === 0 ? "0.00" : "∞";
  const value = numerator / denominator;
  if (!Number.isFinite(value)) return "∞";
  return value.toFixed(Math.min(Math.max(precision, 0), 4));
}

export function formatDeltaBytes(value: number, binary = true): string {
  if (value === 0) return "±0 B";
  const sign = value > 0 ? "+" : "−";
  return `${sign}${formatBytes(Math.abs(value), { binary })}`;
}

export function formatDeltaCount(value: number): string {
  if (value === 0) return "±0";
  return `${value > 0 ? "+" : "−"}${formatCount(Math.abs(value))}`;
}

export function formatKindLabel(kind: DocumentKind): string {
  return isDocumentKind(kind) ? KIND_META[kind].label : "Unknown";
}

export function formatTierLabel(tier: StorageTier): string {
  return isStorageTier(tier) ? TIER_META[tier].label : "Unknown";
}

export function formatAlgorithmLabel(algorithm: ChecksumAlgorithm): string {
  return isChecksumAlgorithm(algorithm)
    ? ALGORITHM_META[algorithm].label
    : "Unknown";
}

export function formatCodecLabel(codec: CompressionCodec): string {
  return isCompressionCodec(codec) ? CODEC_META[codec].label : "Unknown";
}

export function formatSnapshotKindLabel(kind: SnapshotKind): string {
  return isSnapshotKind(kind) ? SNAPSHOT_KIND_META[kind].label : "Unknown";
}

export function formatSeverityLabel(severity: Severity): string {
  return isSeverity(severity) ? SEVERITY_META[severity].label : "Unknown";
}

export function formatSeverityGlyph(severity: Severity): string {
  return isSeverity(severity) ? SEVERITY_META[severity].glyph : "?";
}

export function formatChecksumPair(
  before: string | null,
  after: string | null,
  width = 10,
): string {
  const left = before === null ? "none" : shortChecksum(before, width, 0);
  const right = after === null ? "none" : shortChecksum(after, width, 0);
  return `${left} → ${right}`;
}

export function formatPageRange(
  page: number,
  perPage: number,
  total: number,
): string {
  if (total === 0) return "0 of 0";
  const start = (page - 1) * perPage + 1;
  const end = Math.min(page * perPage, total);
  return `${formatCount(start)}–${formatCount(end)} of ${formatCount(total)}`;
}

export function formatList(values: string[], max = 4): string {
  if (values.length === 0) return "none";
  const shown = values.slice(0, max).map((value) => truncateText(value, 24));
  const remainder = values.length - shown.length;
  return remainder > 0 ? `${shown.join(", ")} +${remainder}` : shown.join(", ");
}

export function formatDuration(ticks: number): string {
  if (!Number.isInteger(ticks) || ticks < 0) return "—";
  if (ticks === 0) return "instant";
  const units: [number, string][] = [
    [1000, "k"],
    [100, "h"],
    [10, "t"],
    [1, "t"],
  ];
  for (const [size, suffix] of units) {
    if (ticks >= size && size > 1) {
      const amount = Math.floor(ticks / size);
      return `${amount}${suffix}${amount * size === ticks ? "" : `+${ticks - amount * size}`}`;
    }
  }
  return `${ticks}${units[units.length - 1][1]}`;
}

export function formatThreshold(value: number, unit = "ticks"): string {
  if (!Number.isFinite(value)) return "—";
  if (value === 0) return `0 ${unit}`;
  if (value === 1) return `1 ${unit.slice(0, -1)}`;
  return `${formatCount(value)} ${unit}`;
}

export function formatStatusLine(
  label: string,
  value: string | number,
  separator = ": ",
): string {
  return `${label}${separator}${value}`;
}

export function formatQuotaState(
  usage: QuotaUsage,
): "empty" | "healthy" | "warning" | "full" {
  if (usage.usedBytes <= 0) return "empty";
  if (usage.maxBytes <= 0 || usage.usedBytes >= usage.maxBytes) return "full";
  const ratio = usage.usedBytes / usage.maxBytes;
  if (ratio >= 0.9) return "warning";
  return "healthy";
}

export function formatRevisionLabel(
  number: number,
  head: number | null,
): string {
  if (head === null) return `r${number}`;
  return number === head ? `r${number} (head)` : `r${number}`;
}

export function formatSearchSummary(
  matched: number,
  total: number,
  query: string,
): string {
  if (query.trim().length === 0)
    return `${pluralize(total, "document")} in vault`;
  return `${pluralize(matched, "match", "matches")} for “${truncateText(query, 32)}” of ${pluralize(total, "document")}`;
}

export function formatChecksumBadge(
  checksum: string,
  algorithm: ChecksumAlgorithm,
): string {
  return `${formatAlgorithmLabel(algorithm)} ${shortChecksum(checksum, 12, 6)}`;
}

export function formatSignedPercent(value: number): string {
  if (!Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "−" : "";
  return `${sign}${Math.abs(value).toFixed(1)}%`;
}

export function formatTickRange(start: number, end: number): string {
  if (end < start) return `${formatTick(start)} —`;
  if (end === start) return formatTick(start);
  return `${formatTick(start)} → ${formatTick(end)}`;
}

export function formatDocumentSubtitle(
  title: string,
  kind: DocumentKind,
  revision: number,
): string {
  return `${formatKindLabel(kind)} · ${truncateText(title, 48)} · r${revision}`;
}

export function formatIssueCode(code: string): string {
  return code
    .replace(/[_-]+/g, " ")
    .trim()
    .split(" ")
    .map((word) =>
      word.length === 0 ? word : word[0].toUpperCase() + word.slice(1),
    )
    .join(" ");
}

export function formatCompactBytes(value: number): string {
  return formatBytes(value, { precision: 0, space: false, binary: true });
}

export function formatOrdinal(value: number): string {
  if (!Number.isInteger(value) || value < 1) return "—";
  const mod100 = value % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${value}th`;
  const mod10 = value % 10;
  const suffix =
    mod10 === 1 ? "st" : mod10 === 2 ? "nd" : mod10 === 3 ? "rd" : "th";
  return `${value}${suffix}`;
}

export function formatBoolean(value: boolean, yes = "yes", no = "no"): string {
  return value ? yes : no;
}

export function formatTruncatedList(values: string[], width: number): string[] {
  return values.map((value) => truncateText(value, width));
}

export function formatAlignmentCell(value: string, width: number): string {
  if (value.length >= width) return truncateText(value, width);
  return value + " ".repeat(width - value.length);
}
