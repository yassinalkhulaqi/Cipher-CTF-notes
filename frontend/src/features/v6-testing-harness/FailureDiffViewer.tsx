import { diffLineKind, diffLines, isDiffEmpty, type CaseResult } from "./types";

export interface FailureDiffViewerProps {
  result: CaseResult | null;
}

export function FailureDiffViewer({ result }: FailureDiffViewerProps) {
  if (result === null) {
    return (
      <section className="v6h-detail" aria-labelledby="v6h-detail-title">
        <h3 id="v6h-detail-title" className="v6h-detail__title">
          Failure details
        </h3>
        <p className="v6h-empty">
          Select a case to inspect its failure details.
        </p>
      </section>
    );
  }
  const failure = result.failure;
  const diff =
    failure !== null && failure.expected && failure.actual
      ? diffLines(result.id, failure.expected, failure.actual)
      : null;
  return (
    <section className="v6h-detail" aria-labelledby="v6h-detail-title">
      <h3 id="v6h-detail-title" className="v6h-detail__title">
        Failure details
      </h3>
      <p className="v6h-detail__case">
        <span className="v6h-detail__name">{result.name}</span>
        <span className={`v6h-badge v6h-badge--${result.status}`}>
          {result.status}
        </span>
      </p>
      {failure === null ? (
        <p className="v6h-empty">This case has no failure details.</p>
      ) : (
        <>
          <p className="v6h-detail__message">{failure.message}</p>
          {failure.path ? (
            <p className="v6h-detail__path">at {failure.path}</p>
          ) : null}
          <dl className="v6h-detail__values">
            <dt>Expected</dt>
            <dd>
              <pre>{failure.expected || "—"}</pre>
            </dd>
            <dt>Actual</dt>
            <dd>
              <pre>{failure.actual || "—"}</pre>
            </dd>
          </dl>
          {diff !== null && !isDiffEmpty(diff) ? (
            <div className="v6h-diff" aria-label={`Diff for ${result.id}`}>
              <p className="v6h-diff__header">
                {diff.added} added · {diff.removed} removed
              </p>
              <ol className="v6h-diff__lines">
                {diff.lines.map((line, index) => (
                  <li
                    key={`${index}-${line.change}`}
                    className={`v6h-diff__line v6h-diff__line--${diffLineKind(line.change)}`}
                  >
                    <span className="v6h-diff__marker" aria-hidden="true">
                      {line.change}
                    </span>
                    <span className="v6h-diff__text">{line.text || " "}</span>
                    <span className="v6h-sr-only">
                      {diffLineKind(line.change)}: {line.text}
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          ) : null}
        </>
      )}
    </section>
  );
}
