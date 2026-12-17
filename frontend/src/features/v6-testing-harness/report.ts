import {
  CaseStatus,
  ReportFormat,
  makeFailure,
  makeReport,
  parseReportFormat,
  reportFailures,
  reportToWire,
  statusLabel,
  summarizeReport,
  suiteStatus,
  type CaseResult,
  type ReportSummary,
  type TestFailure,
  type TestReport,
} from "./types";

export interface CaseInput {
  id: string;
  suite: string;
  name: string;
  status: CaseStatus;
  ticks?: number;
  failure?: TestFailure | null;
}

function marker(status: CaseStatus): string {
  switch (status) {
    case CaseStatus.PASSED:
      return "ok";
    case CaseStatus.FAILED:
      return "FAIL";
    case CaseStatus.SKIPPED:
      return "skip";
    case CaseStatus.ERROR:
      return "ERR";
  }
}

function escapeCell(value: string): string {
  return value.replace(/\|/g, "\\|").replace(/\n/g, " ");
}

export function renderReportText(report: TestReport): string {
  const summary = summarizeReport(report);
  const lines = [
    `RedScribe harness report #${report.sequence} (seed ${report.seed})`,
    `suites=${summary.suites} cases=${summary.cases} passed=${summary.passed} failed=${summary.failed} skipped=${summary.skipped} errors=${summary.errors} ticks=${summary.ticks}`,
    "",
  ];
  for (const suite of report.suites) {
    lines.push(`suite ${suite.id} - ${suite.name} [${suiteStatus(suite)}]`);
    for (const entry of suite.cases) {
      lines.push(
        `  [${marker(entry.status)}] ${entry.name} (${entry.ticks} ticks)`,
      );
      if (entry.failure) {
        if (entry.failure.expected) {
          lines.push(`      expected: ${entry.failure.expected}`);
        }
        if (entry.failure.actual) {
          lines.push(`      actual:   ${entry.failure.actual}`);
        }
        lines.push(`      ${entry.failure.message}`);
      }
    }
    lines.push("");
  }
  lines.push(`RESULT: ${summary.ok ? "PASS" : "FAIL"}`);
  return lines.join("\n");
}

export function renderReportJson(report: TestReport): string {
  return JSON.stringify(reportToWire(report), null, 2);
}

export function renderReportMarkdown(report: TestReport): string {
  const summary = summarizeReport(report);
  const lines = [
    `# Harness report #${report.sequence}`,
    "",
    `- seed: \`${report.seed}\``,
    `- cases: ${summary.cases} (${summary.passed} passed, ${summary.failed} failed, ${summary.skipped} skipped, ${summary.errors} errored)`,
    `- ticks: ${summary.ticks}`,
    `- result: **${summary.ok ? "PASS" : "FAIL"}**`,
    "",
    "| Suite | Case | Status | Ticks |",
    "| --- | --- | --- | --- |",
  ];
  for (const suite of report.suites) {
    for (const entry of suite.cases) {
      lines.push(
        `| ${escapeCell(suite.id)} | ${escapeCell(entry.name)} | ${entry.status} | ${entry.ticks} |`,
      );
    }
  }
  const failures = reportFailures(report);
  if (failures.length > 0) {
    lines.push("", "## Failures", "");
    for (const entry of failures) {
      lines.push(`### ${entry.id} (${entry.status})`, "");
      if (entry.failure) {
        lines.push(entry.failure.message);
        if (entry.failure.expected) {
          lines.push(`- expected: \`${entry.failure.expected}\``);
        }
        if (entry.failure.actual) {
          lines.push(`- actual: \`${entry.failure.actual}\``);
        }
      }
      lines.push("");
    }
  }
  return lines.join("\n");
}

export function renderReport(
  report: TestReport,
  format: ReportFormat | string = ReportFormat.TEXT,
): string {
  const resolved = parseReportFormat(format);
  if (resolved === ReportFormat.JSON) return renderReportJson(report);
  if (resolved === ReportFormat.MARKDOWN) return renderReportMarkdown(report);
  return renderReportText(report);
}

export function failureLine(entry: CaseResult): string {
  const reason = entry.failure
    ? entry.failure.message
    : statusLabel(entry.status);
  return `${entry.id}: ${reason}`;
}

export function failureLines(report: TestReport): string[] {
  return reportFailures(report).map((entry) => failureLine(entry));
}

export function failingCaseIds(report: TestReport): string[] {
  return reportFailures(report).map((entry) => entry.id);
}

export function summaryBadge(summary: ReportSummary): string {
  return summary.ok
    ? `${summary.passed}/${summary.cases} passed`
    : `${summary.failed + summary.errors} failing of ${summary.cases}`;
}

export function passPercent(summary: ReportSummary): number {
  return Math.round(summary.passRatio * 100);
}

export function emptyReport(sequence = 1): TestReport {
  return makeReport(sequence);
}

export function failedCase(
  suite: string,
  name: string,
  message: string,
  details: Partial<Omit<TestFailure, "message">> = {},
  ticks = 0,
): CaseResult {
  return {
    id: `${suite}.${name}`,
    suite,
    name,
    status: CaseStatus.FAILED,
    ticks,
    failure: makeFailure(message, details),
  };
}

export function erroredCase(
  suite: string,
  name: string,
  message: string,
  ticks = 0,
): CaseResult {
  return {
    id: `${suite}.${name}`,
    suite,
    name,
    status: CaseStatus.ERROR,
    ticks,
    failure: makeFailure(message),
  };
}
