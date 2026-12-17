/**
 * Accessible React surface for the v6 theme lab.
 *
 * Every control is keyboard reachable: the density picker is a radiogroup
 * with arrow-key navigation, the motion policy is a labelled select, and the
 * swatch list and contrast table use semantic lists/tables with captions.
 * Status text lives in a polite live region.
 */

import { useRef, type KeyboardEvent, type ReactElement } from "react";
import { Moon, Palette, Play, Square, Sun } from "lucide-react";

import { describeRatio, paletteColor } from "./palette";
import { motionSummary, transitionByName } from "./motion";
import {
  contrastOf,
  motionPlanOf,
  paletteOf,
  profileOf,
  useThemeLabStore,
  type ThemeLabAction,
  type ThemeLabState,
} from "./state";
import {
  DENSITIES,
  Density,
  MOTION_POLICIES,
  MotionPolicy,
  ThemeMode,
  type ColorRole,
  type Token,
} from "./types";
import { tokenList, tokensByGroup } from "./tokens";
import "./theme-motion.css";

const DENSITY_LABELS: Readonly<Record<Density, string>> = {
  compact: "Compact",
  comfortable: "Comfortable",
  spacious: "Spacious",
};

const POLICY_LABELS: Readonly<Record<MotionPolicy, string>> = {
  full: "Full motion",
  subtle: "Subtle motion",
  off: "No motion",
};

const TRANSITION_CHOICES = [
  "fade-in",
  "slide-up",
  "scale-in",
  "fade-out",
  "slide-down",
  "pulse",
  "shake",
  "expand",
  "collapse",
  "reorder",
] as const;

function useLab(): {
  readonly state: ThemeLabState;
  readonly dispatch: (action: ThemeLabAction) => void;
} {
  const store = useThemeLabStore();
  return { state: store, dispatch: store.dispatch };
}

export function ThemeLab(): ReactElement {
  const { state } = useLab();
  return (
    <section
      className="v6-theme"
      aria-labelledby="v6-theme-title"
      data-density={state.density}
      data-mode={state.theme.mode}
      data-motion={state.motion}
    >
      <header className="v6-theme__header">
        <h1 id="v6-theme-title" className="v6-theme__title">
          <Palette aria-hidden="true" size={20} /> Theme &amp; motion lab
        </h1>
        <p className="v6-theme__status" role="status" aria-live="polite">
          {state.status}
        </p>
      </header>
      <div className="v6-theme__grid">
        <SeedPicker />
        <DensitySwitcher />
        <MotionInspector />
        <PaletteSwatches />
        <ContrastChecker />
        <TokenTable />
      </div>
    </section>
  );
}

export function SeedPicker(): ReactElement {
  const { state, dispatch } = useLab();
  const valid = /^#[0-9a-f]{6}$/.test(state.theme.seed);
  return (
    <section className="v6-theme__card" aria-labelledby="v6-theme-seed-title">
      <h2 id="v6-theme-seed-title" className="v6-theme__card-title">
        Seed color
      </h2>
      <div className="v6-theme__seed-row">
        <label className="v6-theme__field" htmlFor="v6-theme-seed">
          <span>Seed hex</span>
          <input
            id="v6-theme-seed"
            className="v6-theme__input"
            type="text"
            inputMode="text"
            spellCheck={false}
            value={state.theme.seed}
            aria-invalid={!valid}
            aria-describedby="v6-theme-seed-hint"
            onChange={(event) =>
              dispatch({ type: "seed/set", seed: event.target.value })
            }
          />
        </label>
        <span
          className="v6-theme__seed-chip"
          style={{ backgroundColor: valid ? state.theme.seed : "transparent" }}
          aria-hidden="true"
        />
      </div>
      <p id="v6-theme-seed-hint" className="v6-theme__hint">
        Six hex digits. The palette is derived deterministically from this hue.
      </p>
      <button
        type="button"
        className="v6-theme__button"
        onClick={() => dispatch({ type: "mode/toggle" })}
      >
        {state.theme.mode === ThemeMode.DARK ? (
          <Sun aria-hidden="true" size={16} />
        ) : (
          <Moon aria-hidden="true" size={16} />
        )}
        Switch to {state.theme.mode === ThemeMode.DARK ? "light" : "dark"}
      </button>
    </section>
  );
}

export function DensitySwitcher(): ReactElement {
  const { state, dispatch } = useLab();
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const activeIndex = DENSITIES.indexOf(state.density);

  const focusAt = (index: number): void => {
    const bounded = (index + DENSITIES.length) % DENSITIES.length;
    dispatch({ type: "density/set", density: DENSITIES[bounded] });
    refs.current[bounded]?.focus();
  };

  const onKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ): void => {
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      event.preventDefault();
      focusAt(index + 1);
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      event.preventDefault();
      focusAt(index - 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusAt(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusAt(DENSITIES.length - 1);
    }
  };

  const metrics = profileOf(state);
  return (
    <section
      className="v6-theme__card"
      aria-labelledby="v6-theme-density-title"
    >
      <h2 id="v6-theme-density-title" className="v6-theme__card-title">
        Density
      </h2>
      <div
        role="radiogroup"
        aria-labelledby="v6-theme-density-title"
        className="v6-theme__segments"
      >
        {DENSITIES.map((density, index) => (
          <button
            key={density}
            ref={(element) => {
              refs.current[index] = element;
            }}
            type="button"
            role="radio"
            aria-checked={state.density === density}
            tabIndex={index === activeIndex ? 0 : -1}
            className="v6-theme__segment"
            onClick={() => dispatch({ type: "density/set", density })}
            onKeyDown={(event) => onKeyDown(event, index)}
          >
            {DENSITY_LABELS[density]}
          </button>
        ))}
      </div>
      <dl className="v6-theme__metrics">
        <div>
          <dt>Row height</dt>
          <dd>{metrics.rowHeight}px</dd>
        </div>
        <div>
          <dt>Control height</dt>
          <dd>{metrics.controlHeight}px</dd>
        </div>
        <div>
          <dt>Spacing</dt>
          <dd>{metrics.spacingMultiplier}x</dd>
        </div>
        <div>
          <dt>Font scale</dt>
          <dd>{metrics.fontScale}x</dd>
        </div>
      </dl>
    </section>
  );
}

export function MotionInspector(): ReactElement {
  const { state, dispatch } = useLab();
  const plan = motionPlanOf(state);
  const resolved = transitionByName(plan, state.selectedTransition);
  return (
    <section className="v6-theme__card" aria-labelledby="v6-theme-motion-title">
      <h2 id="v6-theme-motion-title" className="v6-theme__card-title">
        Motion inspector
      </h2>
      <label className="v6-theme__field" htmlFor="v6-theme-transition">
        <span>Transition</span>
        <select
          id="v6-theme-transition"
          className="v6-theme__input"
          value={state.selectedTransition}
          onChange={(event) =>
            dispatch({ type: "transition/select", name: event.target.value })
          }
        >
          {TRANSITION_CHOICES.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label className="v6-theme__field" htmlFor="v6-theme-policy">
        <span>Policy</span>
        <select
          id="v6-theme-policy"
          className="v6-theme__input"
          value={state.motion}
          onChange={(event) =>
            dispatch({
              type: "motion/set",
              motion: event.target.value as MotionPolicy,
            })
          }
        >
          {MOTION_POLICIES.map((policy) => (
            <option key={policy} value={policy}>
              {POLICY_LABELS[policy]}
            </option>
          ))}
        </select>
      </label>
      <div
        className="v6-theme__motion-stage"
        data-playing={state.playing}
        data-transition={state.selectedTransition}
      >
        <div className="v6-theme__motion-sample" aria-hidden="true" />
        <p className="v6-theme__motion-readout">
          <strong>{resolved.name}</strong> {resolved.durationMs}ms ·{" "}
          {resolved.easing} · {resolved.animate ? "animates" : "static"}
        </p>
      </div>
      <div className="v6-theme__actions">
        <button
          type="button"
          className="v6-theme__button"
          onClick={() => dispatch({ type: "transition/play" })}
          disabled={!resolved.animate}
        >
          <Play aria-hidden="true" size={16} /> Play
        </button>
        <button
          type="button"
          className="v6-theme__button"
          onClick={() => dispatch({ type: "transition/stop" })}
        >
          <Square aria-hidden="true" size={16} /> Stop
        </button>
      </div>
      <p className="v6-theme__hint" role="status" aria-live="polite">
        {motionSummary(plan)}
      </p>
    </section>
  );
}

export function PaletteSwatches(): ReactElement {
  const { state } = useLab();
  const palette = paletteOf(state);
  return (
    <section
      className="v6-theme__card v6-theme__card--wide"
      aria-labelledby="v6-theme-palette-title"
    >
      <h2 id="v6-theme-palette-title" className="v6-theme__card-title">
        Palette · {palette.mode} from {palette.seed}
      </h2>
      <ul className="v6-theme__swatches">
        {palette.swatches.map((swatch) => (
          <li key={swatch.role} className="v6-theme__swatch-item">
            <span
              className="v6-theme__swatch"
              style={{ backgroundColor: swatch.value }}
              aria-hidden="true"
            />
            <span className="v6-theme__swatch-role">{swatch.role}</span>
            <code className="v6-theme__swatch-value">{swatch.value}</code>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ContrastChecker(): ReactElement {
  const { state } = useLab();
  const report = contrastOf(state);
  return (
    <section
      className="v6-theme__card v6-theme__card--wide"
      aria-labelledby="v6-theme-contrast-title"
    >
      <h2 id="v6-theme-contrast-title" className="v6-theme__card-title">
        Contrast checker
      </h2>
      <p
        className={`v6-theme__badge ${report.passed ? "v6-theme__badge--pass" : "v6-theme__badge--fail"}`}
        role="status"
      >
        {report.summary}
      </p>
      <table className="v6-theme__table">
        <caption className="v6-theme__hint">
          WCAG 2.x contrast for semantic role pairs. Normal text needs 4.5:1,
          large text and UI components need 3:1.
        </caption>
        <thead>
          <tr>
            <th scope="col">Pair</th>
            <th scope="col">Ratio</th>
            <th scope="col">Level</th>
            <th scope="col">Needs</th>
            <th scope="col">Result</th>
          </tr>
        </thead>
        <tbody>
          {report.samples.map((sample) => (
            <tr key={sample.pair}>
              <th scope="row">
                <span
                  className="v6-theme__contrast-chip"
                  style={{
                    backgroundColor: sample.background,
                    color: sample.foreground,
                  }}
                >
                  Aa
                </span>{" "}
                {sample.pair}
              </th>
              <td>{describeRatio(sample.ratio)}</td>
              <td>{sample.level}</td>
              <td>{sample.required.toFixed(1)}:1</td>
              <td>
                {sample.passed ? (
                  <span className="v6-theme__badge v6-theme__badge--pass">
                    pass
                  </span>
                ) : (
                  <span className="v6-theme__badge v6-theme__badge--fail">
                    fail
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function TokenRows({
  tokens,
}: {
  readonly tokens: readonly Token[];
}): ReactElement {
  return (
    <tbody>
      {tokens.map((token) => (
        <tr key={token.name}>
          <th scope="row">
            <code>{token.name}</code>
          </th>
          <td>{token.group}</td>
          <td>{token.kind}</td>
          <td>
            {token.group === "color" ? (
              <span
                className="v6-theme__inline-swatch"
                style={{ backgroundColor: token.value }}
              />
            ) : null}
            <code>{token.value}</code>
          </td>
        </tr>
      ))}
    </tbody>
  );
}

export function TokenTable(): ReactElement {
  const { state } = useLab();
  const grouped = tokensByGroup(state.theme.tokens);
  const entries = tokenList(state.theme.tokens);
  return (
    <section
      className="v6-theme__card v6-theme__card--wide"
      aria-labelledby="v6-theme-tokens-title"
    >
      <h2 id="v6-theme-tokens-title" className="v6-theme__card-title">
        Tokens · {entries.length}
      </h2>
      {Object.entries(grouped).map(([group, tokens]) => (
        <details key={group} className="v6-theme__details">
          <summary>
            {group} <span className="v6-theme__count">({tokens.length})</span>
          </summary>
          <table className="v6-theme__table">
            <thead>
              <tr>
                <th scope="col">Token</th>
                <th scope="col">Group</th>
                <th scope="col">Kind</th>
                <th scope="col">Value</th>
              </tr>
            </thead>
            <TokenRows tokens={tokens} />
          </table>
        </details>
      ))}
    </section>
  );
}

export function ColorChip({
  role,
}: {
  readonly role: ColorRole;
}): ReactElement {
  const { state } = useLab();
  const value = paletteColor(paletteOf(state), role);
  return (
    <span
      className="v6-theme__chip"
      style={{ backgroundColor: value }}
      title={`${role}: ${value}`}
    />
  );
}
