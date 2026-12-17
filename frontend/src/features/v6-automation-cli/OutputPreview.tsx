/**
 * Output format previewer: parses a command line and renders the resolved
 * invocation as a table in every supported format.
 */

import { useId } from "react";

import { formatOutput } from "./format";
import { parseArgv } from "./parse";
import { previewRows, useCommandBrowser } from "./state";
import { OUTPUT_FORMATS, formatIssue, type CommandSpec } from "./types";
import "./automation-cli.css";

export interface OutputPreviewProps {
  readonly specs: readonly CommandSpec[];
  readonly title?: string;
}

export function OutputPreview({
  specs,
  title = "Output preview",
}: OutputPreviewProps) {
  const { format, previewArgv, dispatch } = useCommandBrowser();
  const argvId = useId();
  const formatId = useId();
  const parsed = parseArgv(previewArgv, specs);
  const invocation = parsed.invocation;
  const text =
    invocation !== null
      ? formatOutput(["field", "value"], previewRows(invocation), format)
      : "";

  return (
    <section className="ac-preview" aria-label={title}>
      <header className="ac-preview__header">
        <h2 className="ac-preview__title">{title}</h2>
      </header>
      <div className="ac-preview__controls">
        <div className="ac-field">
          <label htmlFor={argvId}>Command line</label>
          <input
            id={argvId}
            type="text"
            spellCheck={false}
            value={previewArgv}
            onChange={(event) =>
              dispatch({ type: "preview/set", argv: event.target.value })
            }
          />
        </div>
        <div className="ac-field">
          <label htmlFor={formatId}>Format</label>
          <select
            id={formatId}
            value={format}
            onChange={(event) =>
              dispatch({
                type: "format/set",
                format: event.target.value as (typeof OUTPUT_FORMATS)[number],
              })
            }
          >
            {OUTPUT_FORMATS.map((entry) => (
              <option key={entry} value={entry}>
                {entry}
              </option>
            ))}
          </select>
        </div>
      </div>
      <div className="ac-preview__status" aria-live="polite">
        {parsed.ok && invocation !== null ? (
          <p className="ac-status ac-status--ok">
            Parsed <code>{invocation.command}</code> successfully.
          </p>
        ) : (
          <ul className="ac-issues" aria-label="Parse issues">
            {parsed.issues.map((issue) => (
              <li key={`${issue.code}:${issue.path}`} className="ac-issue">
                {formatIssue(issue)}
              </li>
            ))}
          </ul>
        )}
      </div>
      {text !== "" && (
        <pre className="ac-preview__output" aria-label="Formatted output">
          {text}
        </pre>
      )}
    </section>
  );
}
