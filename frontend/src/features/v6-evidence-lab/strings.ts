import {
  DEFAULT_STRING_MIN,
  MAX_STRINGS,
  MAX_STRING_MIN,
  MIN_STRING_MIN,
  clamp,
  utf8Text,
  type StringHit,
} from "./types";

export interface StringOptions {
  readonly minLength?: number;
  readonly maxStrings?: number;
  readonly encoding?: "ascii" | "utf8";
}

export function isPrintableByte(value: number): boolean {
  return value >= 32 && value <= 126;
}

export function printableRatio(bytes: Uint8Array): number {
  if (bytes.length === 0) return 0;
  let printable = 0;
  for (const value of bytes) {
    if (isPrintableByte(value) || value === 9 || value === 10 || value === 13) {
      printable += 1;
    }
  }
  return printable / bytes.length;
}

export function extractStrings(
  bytes: Uint8Array,
  options: StringOptions = {},
): readonly StringHit[] {
  const minLength = clamp(
    options.minLength ?? DEFAULT_STRING_MIN,
    MIN_STRING_MIN,
    MAX_STRING_MIN,
  );
  const maxStrings = clamp(options.maxStrings ?? MAX_STRINGS, 1, MAX_STRINGS);
  const encoding = options.encoding ?? "ascii";
  const hits: StringHit[] = [];
  let runStart = -1;
  let run: number[] = [];
  const flush = (): void => {
    if (runStart >= 0 && run.length >= minLength) {
      const raw = Uint8Array.from(run);
      hits.push({
        offset: runStart,
        text: utf8Text(raw),
        encoding,
      });
    }
    runStart = -1;
    run = [];
  };
  for (let index = 0; index < bytes.length; index += 1) {
    const value = bytes[index];
    const accepted =
      isPrintableByte(value) || (encoding === "utf8" && value >= 0x80);
    if (accepted) {
      if (runStart < 0) runStart = index;
      run.push(value);
    } else {
      flush();
    }
    if (hits.length >= maxStrings) break;
  }
  if (hits.length < maxStrings) flush();
  return hits.slice(0, maxStrings);
}

export function filterStrings(
  hits: readonly StringHit[],
  query: string,
): readonly StringHit[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return hits;
  return hits.filter(
    (hit) =>
      hit.text.toLowerCase().includes(needle) ||
      hit.offset.toString(16).includes(needle.replace(/^0x/, "")),
  );
}

export interface StringStats {
  readonly count: number;
  readonly totalLength: number;
  readonly minOffset: number;
  readonly maxOffset: number;
  readonly meanLength: number;
}

export function stringStats(hits: readonly StringHit[]): StringStats {
  if (hits.length === 0) {
    return {
      count: 0,
      totalLength: 0,
      minOffset: 0,
      maxOffset: 0,
      meanLength: 0,
    };
  }
  const totalLength = hits.reduce((sum, hit) => sum + hit.text.length, 0);
  return {
    count: hits.length,
    totalLength,
    minOffset: Math.min(...hits.map((hit) => hit.offset)),
    maxOffset: Math.max(...hits.map((hit) => hit.offset)),
    meanLength: totalLength / hits.length,
  };
}

export function longestString(
  hits: readonly StringHit[],
): StringHit | undefined {
  return hits.reduce<StringHit | undefined>(
    (best, hit) =>
      best === undefined || hit.text.length > best.text.length ? hit : best,
    undefined,
  );
}
