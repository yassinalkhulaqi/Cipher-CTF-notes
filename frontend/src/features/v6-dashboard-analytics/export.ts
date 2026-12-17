import {
  ExportFormat,
  canonicalJson,
  dimensionKeys,
  type AggregateResult,
  type BucketResult,
  type GroupResult,
  type MetricSeries,
} from "./types";

export const BASE_COLUMNS: readonly string[] = [
  "sequence",
  "date",
  "value",
  "label",
];

export function seriesColumns(series: MetricSeries): string[] {
  return [...BASE_COLUMNS, ...dimensionKeys(series)];
}

export function seriesRows(
  series: MetricSeries,
): Array<Record<string, unknown>> {
  const keys = dimensionKeys(series);
  return series.samples.map((sample) => {
    const row: Record<string, unknown> = {
      sequence: sample.sequence,
      date: sample.date,
      value: sample.value,
      label: sample.label,
    };
    for (const key of keys) row[key] = sample.dimensions[key] ?? "";
    return row;
  });
}

export function escapeCsv(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  return /[",\n\r]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function rowsToCsv(
  rows: readonly Record<string, unknown>[],
  columns: readonly string[],
): string {
  const lines = [columns.map((column) => escapeCsv(column)).join(",")];
  for (const row of rows) {
    lines.push(columns.map((column) => escapeCsv(row[column])).join(","));
  }
  return `${lines.join("\n")}\n`;
}

export function toCsv(series: MetricSeries): string {
  return rowsToCsv(seriesRows(series), seriesColumns(series));
}

export function toJson(series: MetricSeries): string {
  return canonicalJson(series);
}

export function exportSeries(
  series: MetricSeries,
  format: ExportFormat,
): string {
  return format === ExportFormat.CSV ? toCsv(series) : toJson(series);
}

export function aggregateRow(result: AggregateResult): Record<string, unknown> {
  return {
    series: result.series,
    kind: result.kind,
    value: result.value,
    count: result.count,
    window: result.window,
  };
}

export function exportAggregate(
  result: AggregateResult,
  format: ExportFormat,
): string {
  if (format === ExportFormat.CSV) {
    const row = aggregateRow(result);
    return rowsToCsv([row], Object.keys(row));
  }
  return canonicalJson(result);
}

export function bucketRows(
  result: BucketResult,
): Array<Record<string, unknown>> {
  return result.buckets.map((bucket) => ({
    key: bucket.key,
    start: bucket.start,
    end: bucket.end,
    count: bucket.count,
    total: bucket.total,
    mean: bucket.mean,
    min: bucket.min,
    max: bucket.max,
    filled: bucket.filled,
  }));
}

export function exportBuckets(
  result: BucketResult,
  format: ExportFormat,
): string {
  if (format === ExportFormat.CSV) {
    const rows = bucketRows(result);
    const columns =
      rows.length > 0
        ? Object.keys(rows[0])
        : ["key", "start", "end", "count", "total"];
    return rowsToCsv(rows, columns);
  }
  return canonicalJson(result);
}

export function groupRows(result: GroupResult): Array<Record<string, unknown>> {
  return result.groups.map((group) => ({
    dimension: group.dimension,
    value: group.value,
    count: group.count,
    total: group.total,
    mean: group.mean,
    min: group.min,
    max: group.max,
  }));
}

export function exportGroups(
  result: GroupResult,
  format: ExportFormat,
): string {
  if (format === ExportFormat.CSV) {
    const rows = groupRows(result);
    const columns =
      rows.length > 0
        ? Object.keys(rows[0])
        : ["dimension", "value", "count", "total", "mean", "min", "max"];
    return rowsToCsv(rows, columns);
  }
  return canonicalJson(result);
}

export function parseCsv(text: string): Array<Record<string, string>> {
  const lines = text
    .replace(/\r\n/g, "\n")
    .split("\n")
    .filter((line) => line.length > 0);
  if (lines.length === 0) return [];
  const header = splitCsvLine(lines[0]);
  return lines.slice(1).map((line) => {
    const fields = splitCsvLine(line);
    if (fields.length !== header.length) {
      throw new Error("CSV row does not match the header width");
    }
    const row: Record<string, string> = {};
    header.forEach((name, index) => {
      row[name] = fields[index];
    });
    return row;
  });
}

function splitCsvLine(line: string): string[] {
  const fields: string[] = [];
  let current = "";
  let quoted = false;
  let index = 0;
  while (index < line.length) {
    const character = line[index];
    if (quoted) {
      if (character === '"') {
        if (line[index + 1] === '"') {
          current += '"';
          index += 1;
        } else {
          quoted = false;
        }
      } else {
        current += character;
      }
    } else if (character === '"') {
      quoted = true;
    } else if (character === ",") {
      fields.push(current);
      current = "";
    } else {
      current += character;
    }
    index += 1;
  }
  fields.push(current);
  return fields;
}
