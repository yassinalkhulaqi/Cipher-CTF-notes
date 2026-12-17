import type { ReportSummary } from "./types";

export interface StatsBarProps {
  summary: ReportSummary;
}

interface StatCell {
  label: string;
  value: number;
  tone: string;
}

export function StatsBar({ summary }: StatsBarProps) {
  const percent = Math.round(summary.passRatio * 100);
  const cells: StatCell[] = [
    { label: "Cases", value: summary.cases, tone: "neutral" },
    { label: "Passed", value: summary.passed, tone: "success" },
    { label: "Failed", value: summary.failed, tone: "danger" },
    { label: "Skipped", value: summary.skipped, tone: "muted" },
    { label: "Errored", value: summary.errors, tone: "warning" },
    { label: "Ticks", value: summary.ticks, tone: "accent" },
  ];
  return (
    <section className="v6h-stats" aria-label="Harness statistics">
      <dl className="v6h-stats__grid">
        {cells.map((cell) => (
          <div
            key={cell.label}
            className={`v6h-stats__cell v6h-stats__cell--${cell.tone}`}
          >
            <dt className="v6h-stats__label">{cell.label}</dt>
            <dd className="v6h-stats__value">{cell.value}</dd>
          </div>
        ))}
      </dl>
      <div
        className="v6h-stats__meter"
        role="progressbar"
        aria-label="Pass ratio"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent}% of cases passed`}
      >
        <span
          className="v6h-stats__meter-fill"
          style={{ width: `${percent}%` }}
        />
      </div>
      <p className="v6h-stats__caption">
        {summary.ok ? "All recorded cases pass." : "Some cases need attention."}
        {` ${percent}% pass ratio across ${summary.suites} suites.`}
      </p>
    </section>
  );
}
