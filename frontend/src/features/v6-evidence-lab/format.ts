import { diffCounts, diffIsEmpty, diffTotal } from "./bundles";
import {
  ACTION_LABELS,
  KIND_LABELS,
  type BundleDiff,
  type CustodyAction,
  type CustodyVerification,
  type EvidenceKind,
} from "./types";

export function formatCount(value: number): string {
  const rounded = Math.trunc(value);
  const sign = rounded < 0 ? "-" : "";
  const digits = Math.abs(rounded).toString();
  return sign + digits.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

export function formatEntropy(value: number): string {
  return `${Math.max(0, Math.min(8, value)).toFixed(2)} bits/byte`;
}

export function formatRatio(value: number): string {
  return `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`;
}

export function formatSpan(offset: number, length: number): string {
  return `0x${offset.toString(16).padStart(8, "0")} + ${formatCount(length)}`;
}

export function truncateMiddle(text: string, max = 40): string {
  if (text.length <= max) return text;
  const half = Math.max(1, Math.floor((max - 1) / 2));
  return `${text.slice(0, half)}…${text.slice(-half)}`;
}

export function pluralize(
  count: number,
  singular: string,
  plural?: string,
): string {
  return count === 1 ? singular : (plural ?? `${singular}s`);
}

export function kindLabel(kind: EvidenceKind): string {
  return KIND_LABELS[kind];
}

export function actionLabel(action: CustodyAction): string {
  return ACTION_LABELS[action];
}

export function verificationLabel(verification: CustodyVerification): string {
  if (verification.ok) {
    return `Chain verified (${formatCount(verification.checked)} events)`;
  }
  const at =
    verification.brokenAt === null ? "?" : formatCount(verification.brokenAt);
  return `Chain broken at #${at}: ${verification.reason}`;
}

export function diffSummary(diff: BundleDiff): string {
  if (diffIsEmpty(diff)) return "Bundles are identical";
  const counts = diffCounts(diff);
  return `${formatCount(diffTotal(diff))} difference(s): +${counts.added} -${counts.removed} ~${counts.changed}`;
}

export function digestLabel(digest: string, length = 12): string {
  return digest ? digest.slice(0, Math.max(1, length)) : "none";
}

export function sizeLabel(size: number): string {
  if (size < 1024) return `${formatCount(size)} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KiB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MiB`;
}
