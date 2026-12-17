/**
 * Pure reducer and Zustand store for the accessibility workbench.
 *
 * Every transition is deterministic: there are no timestamps, ids are derived
 * from the action, and the revision counter is a monotonic integer. The
 * reducer is exported separately from the hook so node:test suites can
 * exercise it without rendering React.
 */

import { create } from "zustand";

import { auditTree, summarizeReport } from "./audit";
import { catalogIndex } from "./locale";
import { readingTokens, resolveMotionFrom, isReadingMode } from "./reading";
import {
  DEFAULT_SHORTCUTS,
  registerShortcut,
  unregisterShortcut,
} from "./keyboard";
import {
  DEFAULT_LOCALE,
  DEFAULT_SETTINGS,
  IssueSeverity,
  MotionPreference,
  ReadingMode,
  directionForLocale,
  localeLabel,
  normalizeLocale,
  type A11ySettings,
  type AuditIssue,
  type AuditReport,
  type Direction,
  type KeyboardConflict,
  type LocaleCatalog,
  type MotionLevel,
  type ReadingTokens,
  type ShortcutSpec,
  type UiNode,
  demoTree,
} from "./types";
import { detectConflicts } from "./keyboard";

export interface A11yState {
  readonly settings: A11ySettings;
  readonly tree: UiNode;
  readonly report: AuditReport;
  readonly catalogs: Readonly<Record<string, LocaleCatalog>>;
  readonly shortcuts: readonly ShortcutSpec[];
  readonly motion: MotionLevel;
  readonly status: string;
  readonly revision: number;
}

export type A11yAction =
  | { readonly type: "tree/set"; readonly tree: UiNode }
  | { readonly type: "tree/audit" }
  | { readonly type: "locale/set"; readonly locale: string }
  | { readonly type: "reading/set"; readonly mode: ReadingMode }
  | {
      readonly type: "motion/set";
      readonly preference: MotionPreference;
      readonly reducedMotion?: boolean;
    }
  | { readonly type: "settings/patch"; readonly patch: Partial<A11ySettings> }
  | { readonly type: "settings/reset" }
  | { readonly type: "shortcut/register"; readonly shortcut: ShortcutSpec }
  | { readonly type: "shortcut/remove"; readonly id: string }
  | { readonly type: "status/set"; readonly status: string }
  | { readonly type: "state/reset" };

export function defaultCatalogs(): readonly LocaleCatalog[] {
  return [
    {
      locale: "en",
      label: "English",
      fallbacks: [],
      messages: {
        "app.title": "RedScribe",
        "audit.issues": "{count} issues",
        "audit.issues.one": "{count} issue",
        "audit.issues.other": "{count} issues",
        "locale.switched": "Language set to {locale}",
        "shortcut.conflict": "Shortcut {chord} is already bound",
      },
    },
    {
      locale: "ar",
      label: "العربية",
      fallbacks: ["en"],
      messages: {
        "app.title": "RedScribe",
        "audit.issues.zero": "لا مشاكل",
        "audit.issues.one": "مشكلة واحدة",
        "audit.issues.two": "مشكلتان",
        "audit.issues.few": "{count} مشاكل",
        "audit.issues.many": "{count} مشكلة",
        "audit.issues.other": "{count} مشكلة",
        "locale.switched": "تم تغيير اللغة إلى {locale}",
      },
    },
  ];
}

export function initialState(overrides: Partial<A11yState> = {}): A11yState {
  const tree = overrides.tree ?? demoTree();
  const settings = overrides.settings ?? DEFAULT_SETTINGS;
  return {
    settings,
    tree,
    report: overrides.report ?? auditTree(tree),
    catalogs: overrides.catalogs ?? catalogIndex(defaultCatalogs()),
    shortcuts: overrides.shortcuts ?? DEFAULT_SHORTCUTS,
    motion:
      overrides.motion ??
      resolveMotionFrom(settings.motionPreference, {
        reducedMotion: settings.reducedMotion,
      }),
    status: overrides.status ?? "Ready",
    revision: overrides.revision ?? 0,
  };
}

function withRevision(state: A11yState, next: Partial<A11yState>): A11yState {
  return {
    ...state,
    ...next,
    revision: state.revision + 1,
  };
}

export function resolveCatalogLocale(
  catalogs: Readonly<Record<string, LocaleCatalog>>,
  locale: string,
): string | null {
  const normalized = normalizeLocale(locale);
  if (normalized in catalogs) return normalized;
  const language = normalized.split("-")[0];
  return language in catalogs ? language : null;
}

export function reduceA11y(state: A11yState, action: A11yAction): A11yState {
  switch (action.type) {
    case "tree/set": {
      const report = auditTree(action.tree);
      return withRevision(state, {
        tree: action.tree,
        report,
        status: `Tree updated: ${action.tree.children.length} top-level nodes`,
      });
    }
    case "tree/audit": {
      const report = auditTree(state.tree);
      return withRevision(state, {
        report,
        status: summarizeReport(report),
      });
    }
    case "locale/set": {
      const resolved = resolveCatalogLocale(state.catalogs, action.locale);
      if (resolved === null) {
        return withRevision(state, {
          status: `Unknown locale: ${action.locale}`,
        });
      }
      return withRevision(state, {
        settings: { ...state.settings, locale: resolved },
        status: `Locale set to ${localeLabel(resolved)}`,
      });
    }
    case "reading/set": {
      if (!isReadingMode(action.mode)) {
        return withRevision(state, {
          status: `Unknown reading mode: ${String(action.mode)}`,
        });
      }
      return withRevision(state, {
        settings: { ...state.settings, readingMode: action.mode },
        status: `Reading mode: ${action.mode}`,
      });
    }
    case "motion/set": {
      const reducedMotion =
        action.reducedMotion ?? state.settings.reducedMotion;
      const motion = resolveMotionFrom(action.preference, { reducedMotion });
      return withRevision(state, {
        settings: {
          ...state.settings,
          motionPreference: action.preference,
          reducedMotion,
        },
        motion,
        status: `Motion: ${motion}`,
      });
    }
    case "settings/patch": {
      const patch = action.patch;
      if (patch.locale !== undefined) {
        const resolved = resolveCatalogLocale(state.catalogs, patch.locale);
        if (resolved === null) {
          return withRevision(state, {
            status: `Unknown locale: ${patch.locale}`,
          });
        }
      }
      const settings: A11ySettings = {
        ...state.settings,
        ...patch,
        locale:
          patch.locale === undefined
            ? state.settings.locale
            : (resolveCatalogLocale(state.catalogs, patch.locale) ??
              state.settings.locale),
      };
      return withRevision(state, {
        settings,
        motion: resolveMotionFrom(settings.motionPreference, {
          reducedMotion: settings.reducedMotion,
        }),
        status: "Settings updated",
      });
    }
    case "settings/reset": {
      return withRevision(state, {
        settings: DEFAULT_SETTINGS,
        motion: resolveMotionFrom(DEFAULT_SETTINGS.motionPreference),
        status: "Settings reset",
      });
    }
    case "shortcut/register": {
      const shortcuts = registerShortcut(state.shortcuts, action.shortcut);
      const conflicts = detectConflicts(shortcuts);
      return withRevision(state, {
        shortcuts,
        status:
          conflicts.length === 0
            ? `Shortcut registered: ${action.shortcut.id}`
            : `Shortcut registered with ${conflicts.length} conflict(s)`,
      });
    }
    case "shortcut/remove": {
      const shortcuts = unregisterShortcut(state.shortcuts, action.id);
      return withRevision(state, {
        shortcuts,
        status: `Shortcut removed: ${action.id}`,
      });
    }
    case "status/set": {
      return withRevision(state, { status: action.status });
    }
    case "state/reset": {
      return initialState();
    }
    default:
      return state;
  }
}

export function conflictsOf(state: A11yState): readonly KeyboardConflict[] {
  return detectConflicts(state.shortcuts);
}

export function directionOf(state: A11yState): Direction {
  return directionForLocale(state.settings.locale);
}

export function tokensOf(state: A11yState): ReadingTokens {
  return readingTokens(state.settings.readingMode);
}

export function availableLocales(state: A11yState): readonly string[] {
  return Object.keys(state.catalogs);
}

export function activeCatalog(state: A11yState): LocaleCatalog | null {
  return state.catalogs[state.settings.locale] ?? null;
}

export function issuesBySeverity(
  state: A11yState,
  severity: IssueSeverity,
): readonly AuditIssue[] {
  return state.report.issues.filter((issue) => issue.severity === severity);
}

export function issueCounts(
  state: A11yState,
): Readonly<Record<IssueSeverity, number>> {
  return state.report.counts;
}

export function failingRules(
  state: A11yState,
): Readonly<Record<string, number>> {
  const counts: Record<string, number> = {};
  for (const issue of state.report.issues) {
    if (issue.severity !== IssueSeverity.ERROR) continue;
    counts[issue.rule] = (counts[issue.rule] ?? 0) + 1;
  }
  const sorted: Record<string, number> = {};
  for (const key of Object.keys(counts).sort()) sorted[key] = counts[key];
  return sorted;
}

export function describeState(state: A11yState): string {
  const direction = directionOf(state);
  return (
    `${state.settings.locale} (${direction}) · ${state.settings.readingMode} · ` +
    `score ${state.report.score} · ${state.report.issues.length} issues`
  );
}

export function recentStatuses(state: A11yState): readonly string[] {
  return state.status.length === 0 ? [] : [state.status];
}

export interface A11yStore {
  readonly state: A11yState;
  readonly dispatch: (action: A11yAction) => void;
}

export const useA11yStore = create<A11yStore>((set) => ({
  state: initialState(),
  dispatch: (action) =>
    set((current) => ({ state: reduceA11y(current.state, action) })),
}));

export function replayActions(
  state: A11yState,
  actions: readonly A11yAction[],
): A11yState {
  return actions.reduce(reduceA11y, state);
}

export function actionLabel(action: A11yAction): string {
  switch (action.type) {
    case "tree/set":
      return `Set tree (${action.tree.id})`;
    case "locale/set":
      return `Set locale ${action.locale}`;
    case "reading/set":
      return `Set reading mode ${action.mode}`;
    case "motion/set":
      return `Set motion ${action.preference}`;
    case "shortcut/register":
      return `Register ${action.shortcut.id}`;
    case "shortcut/remove":
      return `Remove ${action.id}`;
    case "status/set":
      return action.status;
    default:
      return action.type;
  }
}

export function isDefaultLocale(state: A11yState): boolean {
  return state.settings.locale === DEFAULT_LOCALE;
}

export function canSwitchTo(state: A11yState, locale: string): boolean {
  return resolveCatalogLocale(state.catalogs, locale) !== null;
}

export function readingModeOptions(state: A11yState): readonly ReadingMode[] {
  const active = state.settings.readingMode;
  return Object.values(ReadingMode).sort((left, right) => {
    if (left === active) return -1;
    if (right === active) return 1;
    return left.localeCompare(right);
  });
}
