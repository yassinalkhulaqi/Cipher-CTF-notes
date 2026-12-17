import { FlaskConical, Play, RotateCcw } from "lucide-react";

import { combinedReport, engineSuites } from "./api";
import { FailureDiffViewer } from "./FailureDiffViewer";
import { ResultExplorer } from "./ResultExplorer";
import { StatsBar } from "./StatsBar";
import { SuiteTree } from "./SuiteTree";
import { useHarnessStore } from "./state";
import {
  REPORT_FORMATS,
  findCase,
  summarizeReport,
  type ReportFormat,
} from "./types";
import { renderReport } from "./report";

export function HarnessPanel() {
  const engine = useHarnessStore((state) => state.engine);
  const selectedSuite = useHarnessStore((state) => state.selectedSuite);
  const selectedCase = useHarnessStore((state) => state.selectedCase);
  const filter = useHarnessStore((state) => state.filter);
  const format = useHarnessStore((state) => state.format);
  const status = useHarnessStore((state) => state.status);
  const runSuite = useHarnessStore((state) => state.runSuite);
  const runAll = useHarnessStore((state) => state.runAll);
  const selectSuite = useHarnessStore((state) => state.selectSuite);
  const selectCase = useHarnessStore((state) => state.selectCase);
  const setFilter = useHarnessStore((state) => state.setFilter);
  const setFormat = useHarnessStore((state) => state.setFormat);
  const reset = useHarnessStore((state) => state.reset);

  const suites = engineSuites(engine);
  const latestRun =
    engine.runs.length === 0 ? null : engine.runs[engine.runs.length - 1];
  const cases =
    latestRun === null
      ? []
      : latestRun.report.suites.flatMap((suite) => suite.cases);
  const report = combinedReport(engine);
  const summary = summarizeReport(report);
  const selected =
    selectedCase === null ? null : findCase(report, selectedCase);
  const preview = renderReport(report, format);

  return (
    <div className="v6h-panel">
      <header className="v6h-panel__header">
        <div className="v6h-panel__heading">
          <FlaskConical
            aria-hidden="true"
            size={20}
            className="v6h-panel__icon"
          />
          <div>
            <h2 className="v6h-panel__title">Testing harness</h2>
            <p className="v6h-panel__subtitle">
              Deterministic fixtures, properties, goldens and reports for the
              RedScribe codebase.
            </p>
          </div>
        </div>
        <p
          role="status"
          aria-live="polite"
          className={`v6h-toast v6h-toast--${status.tone}`}
        >
          {status.text}
        </p>
      </header>

      <StatsBar summary={summary} />

      <div className="v6h-toolbar" role="toolbar" aria-label="Harness actions">
        <button
          type="button"
          className="v6h-button v6h-button--primary"
          onClick={() => {
            if (selectedSuite !== null) runSuite(selectedSuite);
          }}
          disabled={selectedSuite === null}
        >
          <Play aria-hidden="true" size={14} />
          Run suite
        </button>
        <button type="button" className="v6h-button" onClick={runAll}>
          <Play aria-hidden="true" size={14} />
          Run all
        </button>
        <button
          type="button"
          className="v6h-button v6h-button--ghost"
          onClick={reset}
        >
          <RotateCcw aria-hidden="true" size={14} />
          Reset
        </button>
        <label className="v6h-toolbar__field">
          <span>Report format</span>
          <select
            value={format}
            onChange={(event) => setFormat(event.target.value as ReportFormat)}
          >
            {REPORT_FORMATS.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="v6h-panel__body">
        <SuiteTree
          suites={suites}
          runs={engine.runs}
          selectedSuite={selectedSuite}
          onSelect={selectSuite}
        />
        <ResultExplorer
          cases={cases}
          filter={filter}
          selectedCase={selectedCase}
          onFilterChange={setFilter}
          onSelectCase={selectCase}
        />
        <FailureDiffViewer result={selected} />
      </div>

      <section className="v6h-report" aria-labelledby="v6h-report-title">
        <header className="v6h-report__header">
          <h3 id="v6h-report-title" className="v6h-report__title">
            Report preview
          </h3>
          <span className="v6h-report__meta">
            #{report.sequence} · seed {report.seed} · {summary.cases} cases
          </span>
        </header>
        <pre className="v6h-report__preview" tabIndex={0}>
          {preview}
        </pre>
      </section>
    </div>
  );
}
