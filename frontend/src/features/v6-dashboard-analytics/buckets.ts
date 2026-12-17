import {
  BucketGranularity,
  MAX_LABEL_LENGTH,
  addDays,
  dayNumber,
  daysInMonth,
  formatDateParts,
  isoWeek,
  makeSample,
  makeSeries,
  normalizeDate,
  parseDateText,
  weekdayIndex,
  type BucketResult,
  type MetricSeries,
  type TimeBucket,
} from "./types";

export function bucketStart(
  raw: string,
  granularity: BucketGranularity,
): string {
  const parts = parseDateText(raw);
  if (granularity === BucketGranularity.DAY) return formatDateParts(parts);
  if (granularity === BucketGranularity.WEEK) {
    return addDays(raw, -weekdayIndex(raw));
  }
  return formatDateParts({ year: parts.year, month: parts.month, day: 1 });
}

export function bucketEnd(raw: string, granularity: BucketGranularity): string {
  const start = bucketStart(raw, granularity);
  if (granularity === BucketGranularity.DAY) return start;
  if (granularity === BucketGranularity.WEEK) return addDays(start, 6);
  const parts = parseDateText(start);
  return formatDateParts({
    year: parts.year,
    month: parts.month,
    day: daysInMonth(parts.year, parts.month),
  });
}

export function bucketKey(raw: string, granularity: BucketGranularity): string {
  const parts = parseDateText(raw);
  if (granularity === BucketGranularity.DAY) return formatDateParts(parts);
  if (granularity === BucketGranularity.WEEK) {
    const week = isoWeek(raw);
    return `${week.year}-W${String(week.week).padStart(2, "0")}`;
  }
  return `${String(parts.year).padStart(4, "0")}-${String(parts.month).padStart(2, "0")}`;
}

export function advanceBucket(
  raw: string,
  granularity: BucketGranularity,
): string {
  const start = bucketStart(raw, granularity);
  if (granularity === BucketGranularity.DAY) return addDays(start, 1);
  if (granularity === BucketGranularity.WEEK) return addDays(start, 7);
  const parts = parseDateText(start);
  if (parts.month === 12) {
    return formatDateParts({ year: parts.year + 1, month: 1, day: 1 });
  }
  return formatDateParts({ year: parts.year, month: parts.month + 1, day: 1 });
}

export function bucketDates(
  start: string,
  end: string,
  granularity: BucketGranularity,
): string[] {
  if (dayNumber(parseDateText(start)) > dayNumber(parseDateText(end))) {
    throw new Error("Bucket range start must not be after end");
  }
  const entries: string[] = [];
  let cursor = bucketStart(start, granularity);
  const limit = dayNumber(parseDateText(end));
  while (dayNumber(parseDateText(cursor)) <= limit) {
    entries.push(cursor);
    cursor = advanceBucket(cursor, granularity);
  }
  return entries;
}

export interface BucketOptions {
  start?: string;
  end?: string;
  fillGaps?: boolean;
}

export function bucketSeries(
  series: MetricSeries,
  granularity: BucketGranularity = BucketGranularity.DAY,
  options: BucketOptions = {},
): BucketResult {
  if (series.samples.some((sample) => sample.date === "")) {
    throw new Error("Every sample must carry a date to be bucketed");
  }
  const dates = series.samples.map((sample) => normalizeDate(sample.date));
  let first = options.start ? normalizeDate(options.start) : "";
  let last = options.end ? normalizeDate(options.end) : "";
  if (first === "" && dates.length > 0) {
    first = [...dates].sort()[0];
  }
  if (last === "" && dates.length > 0) {
    last = [...dates].sort()[dates.length - 1];
  }
  if (first === "")
    throw new Error("An empty series requires an explicit start date");
  if (last === "")
    throw new Error("An empty series requires an explicit end date");
  if (dayNumber(parseDateText(first)) > dayNumber(parseDateText(last))) {
    throw new Error("Bucket range start must not be after end");
  }
  const firstDay = dayNumber(parseDateText(first));
  const lastDay = dayNumber(parseDateText(last));
  const grouped = new Map<string, number[]>();
  for (const sample of series.samples) {
    const day = dayNumber(parseDateText(sample.date));
    if (day < firstDay || day > lastDay) continue;
    const key = bucketKey(sample.date, granularity);
    const entries = grouped.get(key) ?? [];
    entries.push(sample.value);
    grouped.set(key, entries);
  }
  const buckets: TimeBucket[] = [];
  const fillGaps = options.fillGaps ?? true;
  for (const cursor of bucketDates(first, last, granularity)) {
    const key = bucketKey(cursor, granularity);
    const entries = grouped.get(key) ?? [];
    const start = bucketStart(cursor, granularity);
    const end = bucketEnd(cursor, granularity);
    if (entries.length > 0) {
      const sum = entries.reduce((acc, value) => acc + value, 0);
      buckets.push({
        key,
        start,
        end,
        count: entries.length,
        total: sum,
        mean: sum / entries.length,
        min: Math.min(...entries),
        max: Math.max(...entries),
        filled: false,
      });
    } else if (fillGaps) {
      buckets.push({
        key,
        start,
        end,
        count: 0,
        total: 0,
        mean: 0,
        min: 0,
        max: 0,
        filled: true,
      });
    }
  }
  const count = buckets.reduce((sum, bucket) => sum + bucket.count, 0);
  const sum = buckets.reduce((acc, bucket) => acc + bucket.total, 0);
  return {
    series: series.name,
    granularity,
    start: buckets.length === 0 ? first : buckets[0].start,
    end: buckets.length === 0 ? last : buckets[buckets.length - 1].end,
    count,
    total: sum,
    buckets,
  };
}

export function bucketKeys(
  series: MetricSeries,
  granularity: BucketGranularity = BucketGranularity.DAY,
  options: BucketOptions = {},
): string[] {
  return bucketSeries(series, granularity, options).buckets.map(
    (bucket) => bucket.key,
  );
}

export function bucketTotals(
  series: MetricSeries,
  granularity: BucketGranularity = BucketGranularity.DAY,
  options: BucketOptions = {},
): number[] {
  return bucketSeries(series, granularity, options).buckets.map(
    (bucket) => bucket.total,
  );
}

export function gapKeys(result: BucketResult): string[] {
  return result.buckets
    .filter((bucket) => bucket.filled)
    .map((bucket) => bucket.key);
}

export function densify(
  series: MetricSeries,
  granularity: BucketGranularity = BucketGranularity.DAY,
  options: BucketOptions = {},
): MetricSeries {
  const result = bucketSeries(series, granularity, options);
  const samples = result.buckets.map((bucket, index) =>
    makeSample({
      sequence: index,
      value: bucket.total,
      date: bucket.start,
      label: bucket.filled ? "gap" : "",
    }),
  );
  return makeSeries({
    name: series.name,
    unit: series.unit,
    description: series.description.slice(0, MAX_LABEL_LENGTH),
    revision: series.revision,
    samples,
  });
}
