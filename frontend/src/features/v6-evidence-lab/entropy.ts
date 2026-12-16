import {
  DEFAULT_ENTROPY_WINDOW,
  MAX_ENTROPY_WINDOW,
  MIN_ENTROPY_WINDOW,
  clamp,
  type EntropyReport,
  type EntropyWindow,
} from "./types";

export function shannonEntropy(bytes: Uint8Array): number {
  if (bytes.length === 0) return 0;
  const counts = new Array<number>(256).fill(0);
  for (const value of bytes) counts[value] += 1;
  let entropy = 0;
  for (const count of counts) {
    if (count === 0) continue;
    const probability = count / bytes.length;
    entropy -= probability * Math.log2(probability);
  }
  return entropy;
}

export function entropyWindows(
  bytes: Uint8Array,
  windowSize = DEFAULT_ENTROPY_WINDOW,
): readonly EntropyWindow[] {
  const size = clamp(windowSize, MIN_ENTROPY_WINDOW, MAX_ENTROPY_WINDOW);
  const windows: EntropyWindow[] = [];
  for (let offset = 0; offset < bytes.length; offset += size) {
    const chunk = bytes.slice(offset, offset + size);
    windows.push({
      offset,
      length: chunk.length,
      entropy: shannonEntropy(chunk),
    });
  }
  return windows;
}

export function entropyReport(
  bytes: Uint8Array,
  windowSize = DEFAULT_ENTROPY_WINDOW,
): EntropyReport {
  const size = clamp(windowSize, MIN_ENTROPY_WINDOW, MAX_ENTROPY_WINDOW);
  return {
    size: bytes.length,
    overall: shannonEntropy(bytes),
    windowSize: size,
    windows: entropyWindows(bytes, size),
  };
}

export function entropyLabel(value: number): string {
  if (value < 1) return "very low";
  if (value < 3.5) return "low";
  if (value < 5) return "moderate";
  if (value < 6.5) return "high";
  if (value < 7.5) return "very high";
  return "near random";
}

export type EntropyTone = "low" | "medium" | "high";

export function entropyTone(value: number): EntropyTone {
  if (value < 3.5) return "low";
  if (value < 6.5) return "medium";
  return "high";
}

export function entropyPercent(value: number): number {
  return Math.round(clamp(value, 0, 8) * 12.5 * 10) / 10;
}

export function meanEntropy(windows: readonly EntropyWindow[]): number {
  if (windows.length === 0) return 0;
  return (
    windows.reduce((sum, window) => sum + window.entropy, 0) / windows.length
  );
}

export function peakWindow(
  windows: readonly EntropyWindow[],
): EntropyWindow | undefined {
  return windows.reduce<EntropyWindow | undefined>(
    (best, window) =>
      best === undefined || window.entropy > best.entropy ? window : best,
    undefined,
  );
}

export function floorWindow(
  windows: readonly EntropyWindow[],
): EntropyWindow | undefined {
  return windows.reduce<EntropyWindow | undefined>(
    (best, window) =>
      best === undefined || window.entropy < best.entropy ? window : best,
    undefined,
  );
}

export function entropyBuckets(
  windows: readonly EntropyWindow[],
): Record<EntropyTone, number> {
  const buckets: Record<EntropyTone, number> = { low: 0, medium: 0, high: 0 };
  for (const window of windows) buckets[entropyTone(window.entropy)] += 1;
  return buckets;
}

export function uniformWindows(windows: readonly EntropyWindow[]): boolean {
  if (windows.length < 2) return true;
  const first = Math.round(windows[0].entropy * 1e6);
  return windows.every((window) => Math.round(window.entropy * 1e6) === first);
}
