/**
 * Pure reducer and Zustand store for the theme lab.
 *
 * Every transition is deterministic: no timestamps, no random ids, and the
 * revision counter is a monotonic integer. The reducer is exported separately
 * from the hook so node:test suites can exercise it without rendering React.
 */

import { create } from "zustand";

import { auditPalette, derivePalette } from "./palette";
import { resolveMotion } from "./motion";
import { themeStylesheet } from "./manifest";
import {
  DENSITY_METRICS,
  buildTheme,
  densityProfile,
  diffTokens,
  mergeTokens,
  summarizeChanges,
  withDensity,
  withMotion,
  type DensityMetrics,
} from "./tokens";
import {
  Density,
  MotionPolicy,
  ThemeMode,
  type ChangeKind,
  type ContrastReport,
  type MotionPlan,
  type Palette,
  type ThemeSpec,
  type TokenChange,
  type TokenMap,
} from "./types";

export const DEFAULT_SEED = "#2563eb";
export const DEFAULT_TRANSITION = "fade-in";

export interface ThemeLabState {
  readonly theme: ThemeSpec;
  readonly density: Density;
  readonly motion: MotionPolicy;
  readonly selectedTransition: string;
  readonly playing: boolean;
  readonly overrides: TokenMap;
  readonly status: string;
  readonly revision: number;
}

export type ThemeLabAction =
  | { readonly type: "seed/set"; readonly seed: string }
  | { readonly type: "mode/set"; readonly mode: ThemeMode }
  | { readonly type: "mode/toggle" }
  | { readonly type: "density/set"; readonly density: Density }
  | { readonly type: "motion/set"; readonly motion: MotionPolicy }
  | { readonly type: "transition/select"; readonly name: string }
  | { readonly type: "transition/play" }
  | { readonly type: "transition/stop" }
  | { readonly type: "tokens/override"; readonly overrides: TokenMap }
  | { readonly type: "status/set"; readonly status: string }
  | { readonly type: "state/reset" };

export function initialState(): ThemeLabState {
  const theme = buildTheme(DEFAULT_SEED, ThemeMode.DARK, {
    id: "theme-dark-2563eb",
    name: "Theme Lab",
    description: "Live preview theme derived from the brand seed",
  });
  return {
    theme,
    density: theme.density,
    motion: theme.motion,
    selectedTransition: DEFAULT_TRANSITION,
    playing: false,
    overrides: {},
    status: "ready",
    revision: 0,
  };
}

function bump(
  state: ThemeLabState,
  patch: Partial<ThemeLabState>,
): ThemeLabState {
  return { ...state, ...patch, revision: state.revision + 1 };
}

function rebuild(
  state: ThemeLabState,
  seed: string,
  mode: ThemeMode,
): ThemeSpec {
  return buildTheme(seed, mode, {
    id: state.theme.id,
    name: state.theme.name,
    description: state.theme.description,
    density: state.density,
    motion: state.motion,
    version: state.theme.version,
  });
}

export function themeLabReducer(
  state: ThemeLabState,
  action: ThemeLabAction,
): ThemeLabState {
  switch (action.type) {
    case "seed/set": {
      try {
        const theme = rebuild(state, action.seed, state.theme.mode);
        return bump(state, {
          theme: {
            ...theme,
            tokens: mergeTokens(theme.tokens, state.overrides),
          },
          status: `seed ${action.seed}`,
        });
      } catch (error) {
        return bump(state, {
          status: `invalid seed: ${error instanceof Error ? error.message : String(error)}`,
        });
      }
    }
    case "mode/set": {
      const theme = rebuild(state, state.theme.seed, action.mode);
      return bump(state, {
        theme: { ...theme, tokens: mergeTokens(theme.tokens, state.overrides) },
        status: `mode ${action.mode}`,
      });
    }
    case "mode/toggle": {
      const mode =
        state.theme.mode === ThemeMode.DARK ? ThemeMode.LIGHT : ThemeMode.DARK;
      const theme = rebuild(state, state.theme.seed, mode);
      return bump(state, {
        theme: { ...theme, tokens: mergeTokens(theme.tokens, state.overrides) },
        status: `mode ${mode}`,
      });
    }
    case "density/set":
      return bump(state, {
        density: action.density,
        theme: withDensity(state.theme, action.density),
        status: `density ${action.density}`,
      });
    case "motion/set":
      return bump(state, {
        motion: action.motion,
        theme: withMotion(state.theme, action.motion),
        status: `motion ${action.motion}`,
      });
    case "transition/select":
      return bump(state, {
        selectedTransition: action.name,
        playing: false,
        status: `transition ${action.name}`,
      });
    case "transition/play":
      return bump(state, {
        playing: true,
        status: `playing ${state.selectedTransition}`,
      });
    case "transition/stop":
      return bump(state, {
        playing: false,
        status: `stopped ${state.selectedTransition}`,
      });
    case "tokens/override": {
      const overrides = mergeTokens(state.overrides, action.overrides);
      return bump(state, {
        overrides,
        theme: {
          ...state.theme,
          tokens: mergeTokens(state.theme.tokens, action.overrides),
        },
        status: `overrode ${Object.keys(action.overrides).length} tokens`,
      });
    }
    case "status/set":
      return bump(state, { status: action.status });
    case "state/reset":
      return initialState();
    default: {
      const exhaustive: never = action;
      return exhaustive;
    }
  }
}

interface ThemeLabStore extends ThemeLabState {
  readonly dispatch: (action: ThemeLabAction) => void;
}

export const useThemeLabStore = create<ThemeLabStore>((set, get) => ({
  ...initialState(),
  dispatch: (action: ThemeLabAction) => set(themeLabReducer(get(), action)),
}));

export function paletteOf(state: ThemeLabState): Palette {
  return derivePalette(state.theme.seed, state.theme.mode);
}

export function contrastOf(state: ThemeLabState): ContrastReport {
  return auditPalette(paletteOf(state));
}

export function motionPlanOf(state: ThemeLabState): MotionPlan {
  return resolveMotion(state.motion);
}

export function metricsOf(state: ThemeLabState): DensityMetrics {
  return DENSITY_METRICS[state.density];
}

export function profileOf(state: ThemeLabState) {
  return densityProfile(state.density);
}

export function stylesheetOf(state: ThemeLabState): string {
  return themeStylesheet(state.theme);
}

export function diffAgainst(
  state: ThemeLabState,
  other: TokenMap,
): {
  readonly changes: readonly TokenChange[];
  readonly counts: Readonly<Record<ChangeKind, number>>;
} {
  const changes = diffTokens(state.theme.tokens, other);
  return { changes, counts: summarizeChanges(changes) };
}
