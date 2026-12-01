/** Theme, density, motion, focus, and direction provider. */

import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  type ReactNode,
} from "react";

import { applyTokens, clearTokens, contrastReport } from "./tokens";
import {
  DEFAULT_PREFERENCE,
  type ContrastPair,
  type Preference,
} from "./types";

export interface ThemeProviderProps {
  preference: Preference;
  children: ReactNode;
  target?: HTMLElement | null;
  announce?: (message: string) => void;
}

export interface ThemeContextValue {
  preference: Preference;
  attributes: Record<string, string>;
  contrast: ContrastPair[];
  reducedMotion: boolean;
}

const ThemeContext = createContext<ThemeContextValue>({
  preference: DEFAULT_PREFERENCE,
  attributes: {},
  contrast: [],
  reducedMotion: false,
});

export function preferenceAttributes(
  preference: Preference,
): Record<string, string> {
  return {
    "data-v5-theme": preference.theme,
    "data-v5-density": preference.density,
    "data-v5-motion": preference.motion,
    "data-v5-contrast": preference.highContrast ? "high" : "normal",
    "data-v5-focus": preference.focusRegion,
    dir: preference.direction,
  };
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || !window.matchMedia) return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function ThemeProvider({
  preference,
  children,
  target,
  announce,
}: ThemeProviderProps) {
  const attributes = useMemo(
    () => preferenceAttributes(preference),
    [preference],
  );
  const contrast = useMemo(() => contrastReport(preference), [preference]);
  const reducedMotion = prefersReducedMotion();

  useEffect(() => {
    const element =
      target ??
      (typeof document === "undefined" ? null : document.documentElement);
    if (!element) return;
    applyTokens(element, preference);
    for (const [name, value] of Object.entries(attributes)) {
      element.setAttribute(name, value);
    }
    return () => {
      clearTokens(element);
      for (const name of Object.keys(attributes)) {
        element.removeAttribute(name);
      }
    };
  }, [preference, attributes, target]);

  useEffect(() => {
    if (!announce) return;
    announce(
      `Theme ${preference.theme}, ${preference.density} density, ` +
        `${preference.highContrast ? "high contrast" : "standard contrast"}`,
    );
  }, [preference.theme, preference.density, preference.highContrast, announce]);

  const value = useMemo<ThemeContextValue>(
    () => ({ preference, attributes, contrast, reducedMotion }),
    [preference, attributes, contrast, reducedMotion],
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  return useContext(ThemeContext);
}

export function themeSummary(value: ThemeContextValue): string {
  const weakest = value.contrast.reduce(
    (lowest, pair) => (pair.ratio < lowest.ratio ? pair : lowest),
    value.contrast[0] ?? { label: "none", ratio: 0, level: "Fail" as const },
  );
  return `${value.preference.theme}/${value.preference.density} | weakest ${weakest.label} ${weakest.level}`;
}
