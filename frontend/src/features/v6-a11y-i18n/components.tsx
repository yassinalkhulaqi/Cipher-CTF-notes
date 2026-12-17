/**
 * Accessible React surface for the v6 a11y/i18n workbench.
 *
 * Every control is keyboard reachable: the focus demo uses a roving tabindex
 * inside a `toolbar`, the reading-mode picker implements a `radiogroup` with
 * arrow-key navigation, and native inputs carry visible labels. Filter chips
 * are `aria-pressed` toggles and status text lives in polite live regions.
 */

import { useRef, useState, type KeyboardEvent, type ReactElement } from "react";

import { auditPair, describeRatio } from "./contrast";
import { formatChord } from "./keyboard";
import { readingTokens } from "./reading";
import {
  availableLocales,
  conflictsOf,
  directionOf,
  issuesBySeverity,
  tokensOf,
  useA11yStore,
  type A11yAction,
} from "./state";
import {
  IssueSeverity,
  MotionPreference,
  ReadingMode,
  directionForLocale,
  localeLabel,
  type AuditIssue,
  type KeyChord,
} from "./types";

const FOCUS_ACTIONS: readonly string[] = [
  "Save note",
  "Attach evidence",
  "Flag finding",
];

export function A11yWorkbench(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const direction = directionOf(state);
  return (
    <section
      className="v6-a11y"
      aria-labelledby="v6-a11y-title"
      dir={direction}
      data-reading-mode={state.settings.readingMode}
      data-motion={state.motion}
    >
      <header className="v6-a11y__header">
        <h1 id="v6-a11y-title" className="v6-a11y__title">
          Accessibility &amp; internationalization
        </h1>
        <p className="v6-a11y__status" role="status" aria-live="polite">
          {state.status}
        </p>
      </header>
      <div className="v6-a11y__grid">
        <FocusVisibleDemo />
        <LocaleSwitcher />
        <RtlPreview />
        <ReadingModeSwitcher />
        <MotionControl />
        <AuditResults />
        <ShortcutTable />
      </div>
    </section>
  );
}

export function FocusVisibleDemo(): ReactElement {
  const [active, setActive] = useState(0);
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  const focusAt = (index: number): void => {
    const bounded = (index + FOCUS_ACTIONS.length) % FOCUS_ACTIONS.length;
    setActive(bounded);
    refs.current[bounded]?.focus();
  };

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      focusAt(active + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      focusAt(active - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusAt(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusAt(FOCUS_ACTIONS.length - 1);
    }
  };

  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-focus-title">
      <h2 id="v6-a11y-focus-title" className="v6-a11y__heading">
        Focus visible
      </h2>
      <p id="v6-a11y-focus-help" className="v6-a11y__hint">
        Tab into the toolbar, then use the arrow keys, Home and End. A roving
        tabindex keeps only one action in the tab order.
      </p>
      <div
        role="toolbar"
        aria-label="Focus demo actions"
        aria-describedby="v6-a11y-focus-help"
        className="v6-a11y__toolbar"
        onKeyDown={onKeyDown}
      >
        {FOCUS_ACTIONS.map((label, index) => (
          <button
            key={label}
            ref={(element) => {
              refs.current[index] = element;
            }}
            type="button"
            className="v6-a11y__button"
            tabIndex={index === active ? 0 : -1}
            aria-pressed={index === active}
            onClick={() => setActive(index)}
          >
            {label}
          </button>
        ))}
      </div>
      <p className="v6-a11y__hint" aria-live="polite">
        Active action: {FOCUS_ACTIONS[active]}
      </p>
    </section>
  );
}

export function LocaleSwitcher(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const dispatch = useA11yStore((store) => store.dispatch);
  const locales = availableLocales(state);
  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-locale-title">
      <h2 id="v6-a11y-locale-title" className="v6-a11y__heading">
        Language
      </h2>
      <fieldset className="v6-a11y__fieldset">
        <legend className="v6-a11y__legend">Interface language</legend>
        {locales.map((locale) => {
          const inputId = `v6-a11y-locale-${locale.replace(/[^a-z0-9]/gi, "-")}`;
          return (
            <div className="v6-a11y__choice" key={locale}>
              <input
                id={inputId}
                type="radio"
                name="v6-a11y-locale"
                value={locale}
                checked={state.settings.locale === locale}
                onChange={() =>
                  dispatch({ type: "locale/set", locale } satisfies A11yAction)
                }
              />
              <label htmlFor={inputId} lang={locale}>
                {localeLabel(locale)}{" "}
                <span className="v6-a11y__tag" dir="ltr">
                  {locale} · {directionForLocale(locale)}
                </span>
              </label>
            </div>
          );
        })}
      </fieldset>
    </section>
  );
}

export function RtlPreview(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const direction = directionOf(state);
  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-rtl-title">
      <h2 id="v6-a11y-rtl-title" className="v6-a11y__heading">
        Direction preview
      </h2>
      <div
        className="v6-a11y__preview"
        dir={direction}
        lang={state.settings.locale}
        data-direction={direction}
      >
        <p className="v6-a11y__preview-text">
          The quick brown fox jumps over the lazy dog. النص العربي يقرأ من
          اليمين إلى اليسار.
        </p>
        <ul className="v6-a11y__preview-list">
          <li>Logical padding and borders flip with direction.</li>
          <li>Icons and badges keep their intrinsic order.</li>
          <li>Focus rings follow the reading edge.</li>
        </ul>
        <button type="button" className="v6-a11y__button">
          Preview action
        </button>
      </div>
      <p className="v6-a11y__hint">
        Current direction: <strong>{direction}</strong>. The stylesheet uses
        logical properties, so the same markup adapts.
      </p>
    </section>
  );
}

export function ReadingModeSwitcher(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const dispatch = useA11yStore((store) => store.dispatch);
  const tokens = tokensOf(state);
  const modes = Object.values(ReadingMode);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>): void => {
    const index = modes.indexOf(state.settings.readingMode);
    let next: ReadingMode | null = null;
    if (event.key === "ArrowDown" || event.key === "ArrowRight") {
      next = modes[(index + 1) % modes.length];
    } else if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
      next = modes[(index - 1 + modes.length) % modes.length];
    }
    if (next !== null) {
      event.preventDefault();
      dispatch({ type: "reading/set", mode: next });
    }
  };

  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-reading-title">
      <h2 id="v6-a11y-reading-title" className="v6-a11y__heading">
        Reading mode
      </h2>
      <div
        role="radiogroup"
        aria-labelledby="v6-a11y-reading-title"
        className="v6-a11y__segmented"
        onKeyDown={onKeyDown}
      >
        {modes.map((mode) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={state.settings.readingMode === mode}
            className="v6-a11y__segment"
            onClick={() => dispatch({ type: "reading/set", mode })}
          >
            {mode}
          </button>
        ))}
      </div>
      <p
        className="v6-a11y__sample"
        style={{
          fontFamily: tokens.fontFamily,
          fontSize: `${tokens.fontSize}px`,
          lineHeight: tokens.lineHeight,
          letterSpacing: `${tokens.letterSpacing}px`,
          wordSpacing: `${tokens.wordSpacing}px`,
          maxWidth: `${tokens.maxWidth}px`,
        }}
      >
        Findings are easier to read when the line length, spacing and type size
        match the reader. This paragraph applies the active token set.
      </p>
      <dl className="v6-a11y__facts">
        <div>
          <dt>Line height</dt>
          <dd>{tokens.lineHeight}</dd>
        </div>
        <div>
          <dt>Measure</dt>
          <dd>{tokens.maxWidth}px</dd>
        </div>
        <div>
          <dt>Letter spacing</dt>
          <dd>{tokens.letterSpacing}px</dd>
        </div>
      </dl>
    </section>
  );
}

export function MotionControl(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const dispatch = useA11yStore((store) => store.dispatch);
  const preferences = Object.values(MotionPreference);
  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-motion-title">
      <h2 id="v6-a11y-motion-title" className="v6-a11y__heading">
        Motion
      </h2>
      <div className="v6-a11y__choice">
        <input
          id="v6-a11y-reduced-motion"
          type="checkbox"
          checked={state.settings.reducedMotion}
          onChange={(event) =>
            dispatch({
              type: "motion/set",
              preference: state.settings.motionPreference,
              reducedMotion: event.target.checked,
            })
          }
        />
        <label htmlFor="v6-a11y-reduced-motion">
          Reduce motion (follows the OS preference)
        </label>
      </div>
      <div className="v6-a11y__field">
        <label htmlFor="v6-a11y-motion-preference" className="v6-a11y__legend">
          Motion preference
        </label>
        <select
          id="v6-a11y-motion-preference"
          className="v6-a11y__select"
          value={state.settings.motionPreference}
          onChange={(event) =>
            dispatch({
              type: "motion/set",
              preference: event.target.value as MotionPreference,
            })
          }
        >
          {preferences.map((preference) => (
            <option key={preference} value={preference}>
              {preference}
            </option>
          ))}
        </select>
      </div>
      <p className="v6-a11y__hint" role="status">
        Resolved level: <strong>{state.motion}</strong>
      </p>
      <div className="v6-a11y__motion-track" aria-hidden="true">
        <span className="v6-a11y__motion-dot" />
      </div>
    </section>
  );
}

export function AuditResults(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const dispatch = useA11yStore((store) => store.dispatch);
  const [filter, setFilter] = useState<IssueSeverity | "all">("all");
  const issues =
    filter === "all" ? state.report.issues : issuesBySeverity(state, filter);
  const options: readonly (IssueSeverity | "all")[] = [
    "all",
    ...(Object.values(IssueSeverity) as IssueSeverity[]),
  ];
  return (
    <section className="v6-a11y__panel" aria-labelledby="v6-a11y-audit-title">
      <h2 id="v6-a11y-audit-title" className="v6-a11y__heading">
        Audit results
      </h2>
      <p className="v6-a11y__hint">
        Score <strong>{state.report.score}</strong>/100 ·{" "}
        {state.report.nodeCount} nodes ·{" "}
        {state.report.passed ? "passing" : "blocking errors"}
      </p>
      <div
        role="group"
        aria-label="Filter by severity"
        className="v6-a11y__chips"
      >
        {options.map((option) => (
          <button
            key={option}
            type="button"
            className="v6-a11y__chip"
            aria-pressed={filter === option}
            onClick={() => setFilter(option)}
          >
            {option} (
            {option === "all"
              ? state.report.issues.length
              : state.report.counts[option]}
            )
          </button>
        ))}
      </div>
      <p className="v6-a11y__visually-hidden" aria-live="polite">
        {issues.length} issues shown
      </p>
      {issues.length === 0 ? (
        <p className="v6-a11y__hint">No issues for this filter.</p>
      ) : (
        <ul className="v6-a11y__issues" aria-label="Audit issues">
          {issues.map((issue) => (
            <AuditIssueItem key={`${issue.rule}-${issue.path}`} issue={issue} />
          ))}
        </ul>
      )}
      <button
        type="button"
        className="v6-a11y__button"
        onClick={() => dispatch({ type: "tree/audit" })}
      >
        Re-run audit
      </button>
    </section>
  );
}

export function AuditIssueItem({
  issue,
}: {
  readonly issue: AuditIssue;
}): ReactElement {
  return (
    <li className="v6-a11y__issue" data-severity={issue.severity}>
      <span
        className="v6-a11y__badge"
        data-severity={issue.severity}
        aria-hidden="true"
      >
        {issue.severity}
      </span>
      <span className="v6-a11y__rule">{issue.rule}</span>
      <code className="v6-a11y__path">{issue.path}</code>
      <p className="v6-a11y__message">{issue.message}</p>
      <p className="v6-a11y__hint">Fix: {issue.hint}</p>
    </li>
  );
}

export function ShortcutTable(): ReactElement {
  const state = useA11yStore((store) => store.state);
  const conflicts = conflictsOf(state);
  return (
    <section
      className="v6-a11y__panel v6-a11y__panel--wide"
      aria-labelledby="v6-a11y-shortcuts-title"
    >
      <h2 id="v6-a11y-shortcuts-title" className="v6-a11y__heading">
        Keyboard shortcuts
      </h2>
      {conflicts.length > 0 ? (
        <ul className="v6-a11y__conflicts" aria-label="Shortcut conflicts">
          {conflicts.map((conflict) => (
            <li
              key={`${conflict.kind}-${conflict.chord.key}`}
              className="v6-a11y__conflict"
              data-severity={conflict.severity}
            >
              <strong>{conflict.kind}</strong> <Kbd chord={conflict.chord} />{" "}
              {conflict.hint}
            </li>
          ))}
        </ul>
      ) : (
        <p className="v6-a11y__hint">No conflicts.</p>
      )}
      <table className="v6-a11y__table">
        <caption className="v6-a11y__visually-hidden">
          Registered keyboard shortcuts by scope
        </caption>
        <thead>
          <tr>
            <th scope="col">Command</th>
            <th scope="col">Shortcut</th>
            <th scope="col">Scope</th>
          </tr>
        </thead>
        <tbody>
          {state.shortcuts.map((entry) => (
            <tr key={entry.id}>
              <th scope="row">{entry.title}</th>
              <td>
                <Kbd chord={entry.chord} />
              </td>
              <td>{entry.scope}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function Kbd({ chord }: { readonly chord: KeyChord }): ReactElement {
  return (
    <kbd className="v6-a11y__kbd" aria-label={formatChord(chord)}>
      {formatChord(chord)}
    </kbd>
  );
}

export function ContrastBadge({
  label,
  foreground,
  background,
  large = false,
}: {
  readonly label: string;
  readonly foreground: string;
  readonly background: string;
  readonly large?: boolean;
}): ReactElement {
  const sample = auditPair(label, foreground, background, { large });
  const required = large ? 3 : 4.5;
  const passes = sample.ratio >= required;
  return (
    <span
      className="v6-a11y__contrast"
      data-pass={passes}
      role="status"
      style={{ color: foreground, backgroundColor: background }}
    >
      {describeRatio(sample.ratio, large)} {passes ? "pass" : "fail"}
    </span>
  );
}

export function ReadingSample({
  mode,
}: {
  readonly mode: ReadingMode;
}): ReactElement {
  const tokens = readingTokens(mode);
  return (
    <p
      className="v6-a11y__sample"
      style={{
        fontFamily: tokens.fontFamily,
        fontSize: `${tokens.fontSize}px`,
        lineHeight: tokens.lineHeight,
        letterSpacing: `${tokens.letterSpacing}px`,
        maxWidth: `${tokens.maxWidth}px`,
      }}
    >
      {mode}: the same sentence rendered with this mode&apos;s tokens.
    </p>
  );
}
