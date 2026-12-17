/**
 * Detail panel for one command specification.
 */

import { FlagType, type CommandSpec } from "./types";

export interface CommandDetailProps {
  readonly spec: CommandSpec | null;
}

function defaultValue(value: unknown): string {
  if (value === null || value === undefined) return "";
  return JSON.stringify(value);
}

export function CommandDetail({ spec }: CommandDetailProps) {
  if (spec === null) {
    return (
      <section
        className="ac-detail ac-detail--empty"
        aria-label="Command detail"
      >
        <p>Select a command to inspect its arguments, flags and examples.</p>
      </section>
    );
  }
  return (
    <section className="ac-detail" aria-label={`${spec.name} detail`}>
      <header className="ac-detail__header">
        <h2 className="ac-detail__title">{spec.name}</h2>
        <span className="ac-badge">{spec.category}</span>
        {spec.hidden && (
          <span className="ac-badge ac-badge--muted">hidden</span>
        )}
      </header>
      <p className="ac-detail__summary">{spec.summary}</p>
      <p className="ac-detail__usage">
        <code>{spec.usage}</code>
      </p>
      {spec.aliases.length > 0 && (
        <p className="ac-detail__aliases">
          <span className="ac-detail__label">Aliases</span>
          {spec.aliases.map((alias) => (
            <span key={alias} className="ac-chip">
              {alias}
            </span>
          ))}
        </p>
      )}
      {spec.positionals.length > 0 && (
        <div className="ac-detail__block">
          <h3 id={`${spec.name}-arguments`}>Arguments</h3>
          <table
            className="ac-table"
            aria-labelledby={`${spec.name}-arguments`}
          >
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Kind</th>
                <th scope="col">Summary</th>
              </tr>
            </thead>
            <tbody>
              {spec.positionals.map((positional) => (
                <tr key={positional.name}>
                  <td>
                    <code>{positional.name}</code>
                  </td>
                  <td>
                    {positional.variadic
                      ? "variadic"
                      : positional.required
                        ? "required"
                        : "optional"}
                    {positional.choices.length > 0 &&
                      ` (${positional.choices.join("|")})`}
                  </td>
                  <td>{positional.summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {spec.flags.length > 0 && (
        <div className="ac-detail__block">
          <h3 id={`${spec.name}-options`}>Options</h3>
          <table className="ac-table" aria-labelledby={`${spec.name}-options`}>
            <thead>
              <tr>
                <th scope="col">Flag</th>
                <th scope="col">Type</th>
                <th scope="col">Default</th>
                <th scope="col">Summary</th>
              </tr>
            </thead>
            <tbody>
              {spec.flags.map((flag) => (
                <tr
                  key={flag.name}
                  className={flag.hidden ? "ac-row--muted" : undefined}
                >
                  <td>
                    <code>
                      {flag.short ? `-${flag.short}, ` : ""}--{flag.name}
                    </code>
                    {flag.repeatable && (
                      <span className="ac-chip">repeatable</span>
                    )}
                  </td>
                  <td>
                    {flag.type === FlagType.CHOICE
                      ? flag.choices.join("|")
                      : flag.type}
                  </td>
                  <td>{defaultValue(flag.default)}</td>
                  <td>{flag.summary}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {spec.examples.length > 0 && (
        <div className="ac-detail__block">
          <h3>Examples</h3>
          <ul className="ac-examples">
            {spec.examples.map((example) => (
              <li key={example.argv} className="ac-example">
                <code>{example.argv}</code>
                {example.summary && <span>{example.summary}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
