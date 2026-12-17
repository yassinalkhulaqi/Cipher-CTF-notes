import { create } from "zustand";

import { ErrorCatalog, defaultErrorCatalog, type AppError } from "./errors";
import {
  DEFAULT_TOURS,
  TourProgress,
  completeStep as completeTourStep,
  resetProgress,
  resumeProgress,
  skipProgress,
  startProgress,
  tourStatus,
  type Tour,
} from "./onboarding";
import {
  FlagError,
  FlagSet,
  defaultFlagSet,
  evaluateAll,
  evaluateFlag,
  type FlagEvaluation,
} from "./flags";
import {
  EmptyStateCatalog,
  SkeletonLibrary,
  defaultEmptyCatalog,
  defaultSkeletonLibrary,
  type EmptyState,
} from "./surfaces";
import { DEFAULT_NOTES, type ReleaseNotes } from "./notes";
import { ErrorDomain, type EmptySurface, type TourStatus } from "./types";

export const ReleaseTab = {
  ONBOARDING: "onboarding",
  SURFACES: "surfaces",
  ERRORS: "errors",
  FLAGS: "flags",
  NOTES: "notes",
} as const;
export type ReleaseTab = (typeof ReleaseTab)[keyof typeof ReleaseTab];

export const RELEASE_TABS: readonly ReleaseTab[] = Object.values(ReleaseTab);

export type StatusTone = "info" | "success" | "warning" | "error";

export interface StatusMessage {
  text: string;
  tone: StatusTone;
  sequence: number;
}

export interface ReleasePolishState {
  tab: ReleaseTab;
  tours: readonly Tour[];
  activeTourId: string;
  progress: Record<string, TourProgress>;
  emptyStates: EmptyStateCatalog;
  skeletons: SkeletonLibrary;
  errors: ErrorCatalog;
  errorQuery: string;
  errorDomain: ErrorDomain | "all";
  flags: FlagSet;
  flagSubject: string;
  overrides: Record<string, boolean>;
  notes: ReleaseNotes;
  status: StatusMessage;
  setTab: (tab: ReleaseTab) => void;
  selectTour: (tourId: string) => void;
  startTour: (tourId: string) => void;
  completeStep: (stepId: string, interacted?: boolean) => void;
  skipTour: () => void;
  resumeTour: () => void;
  resetTour: () => void;
  setErrorQuery: (query: string) => void;
  setErrorDomain: (domain: ErrorDomain | "all") => void;
  clearErrorFilters: () => void;
  setFlagSubject: (subject: string) => void;
  toggleFlagOverride: (key: string) => void;
  clearOverrides: () => void;
  replaceEmptyState: (state: EmptyState) => void;
  setStatus: (text: string, tone?: StatusTone) => void;
}

export function activeTour(
  tours: readonly Tour[],
  activeTourId: string,
): Tour | null {
  return tours.find((tour) => tour.id === activeTourId) ?? null;
}

export function progressFor(
  progress: Record<string, TourProgress>,
  tour: Tour,
): TourProgress {
  return progress[tour.id] ?? startProgress(tour);
}

export function statusFor(
  progress: Record<string, TourProgress>,
  tour: Tour,
): TourStatus {
  return tourStatus(tour, progressFor(progress, tour));
}

export function effectiveEvaluation(
  flags: FlagSet,
  overrides: Record<string, boolean>,
  key: string,
  subject: string,
): FlagEvaluation {
  const definition = flags.definitions.find((item) => item.key === key) ?? null;
  if (definition === null) {
    throw new FlagError("flags.unknown_flag", `Unknown feature flag: ${key}`);
  }
  const base = evaluateFlag(definition, subject);
  const override = overrides[key];
  if (override === undefined) return base;
  return {
    ...base,
    enabled: override,
    reason: base.reason,
  };
}

export function evaluationsFor(
  flags: FlagSet,
  overrides: Record<string, boolean>,
  subject: string,
): FlagEvaluation[] {
  return evaluateAll(flags, subject).map((evaluation) => {
    const override = overrides[evaluation.key];
    return override === undefined
      ? evaluation
      : { ...evaluation, enabled: override };
  });
}

export function filteredErrors(
  catalog: ErrorCatalog,
  query: string,
  domain: ErrorDomain | "all",
): AppError[] {
  const matches = catalog.search(query);
  return domain === "all"
    ? matches
    : matches.filter((entry) => entry.domain === domain);
}

export function defaultReleaseState(): Pick<
  ReleasePolishState,
  | "tab"
  | "tours"
  | "activeTourId"
  | "progress"
  | "emptyStates"
  | "skeletons"
  | "errors"
  | "errorQuery"
  | "errorDomain"
  | "flags"
  | "flagSubject"
  | "overrides"
  | "notes"
> {
  return {
    tab: ReleaseTab.ONBOARDING,
    tours: DEFAULT_TOURS,
    activeTourId: DEFAULT_TOURS[0].id,
    progress: {},
    emptyStates: defaultEmptyCatalog(),
    skeletons: defaultSkeletonLibrary(),
    errors: defaultErrorCatalog(),
    errorQuery: "",
    errorDomain: "all",
    flags: defaultFlagSet(),
    flagSubject: "user-42",
    overrides: {},
    notes: DEFAULT_NOTES,
  };
}

let statusSequence = 0;

export const useReleasePolishStore = create<ReleasePolishState>((set) => ({
  ...defaultReleaseState(),
  status: { text: "Release polish ready", tone: "info", sequence: 0 },

  setTab: (tab) => set({ tab }),

  selectTour: (tourId) =>
    set((state) => ({
      activeTourId: state.tours.some((tour) => tour.id === tourId)
        ? tourId
        : state.activeTourId,
    })),

  startTour: (tourId) =>
    set((state) => {
      const tour = state.tours.find((item) => item.id === tourId);
      if (tour === undefined) return state;
      return {
        activeTourId: tourId,
        progress: {
          ...state.progress,
          [tourId]: state.progress[tourId] ?? startProgress(tour),
        },
      };
    }),

  completeStep: (stepId, interacted = false) =>
    set((state) => {
      const tour = activeTour(state.tours, state.activeTourId);
      if (tour === null) return state;
      const current = progressFor(state.progress, tour);
      try {
        const updated = completeTourStep(tour, current, stepId, interacted);
        return {
          progress: { ...state.progress, [tour.id]: updated },
        };
      } catch (error) {
        statusSequence += 1;
        return {
          status: {
            text: error instanceof Error ? error.message : "Step failed",
            tone: "warning",
            sequence: statusSequence,
          },
        };
      }
    }),

  skipTour: () =>
    set((state) => {
      const tour = activeTour(state.tours, state.activeTourId);
      if (tour === null) return state;
      return {
        progress: {
          ...state.progress,
          [tour.id]: skipProgress(progressFor(state.progress, tour)),
        },
      };
    }),

  resumeTour: () =>
    set((state) => {
      const tour = activeTour(state.tours, state.activeTourId);
      if (tour === null) return state;
      return {
        progress: {
          ...state.progress,
          [tour.id]: resumeProgress(progressFor(state.progress, tour)),
        },
      };
    }),

  resetTour: () =>
    set((state) => {
      const tour = activeTour(state.tours, state.activeTourId);
      if (tour === null) return state;
      return {
        progress: {
          ...state.progress,
          [tour.id]: resetProgress(progressFor(state.progress, tour)),
        },
      };
    }),

  setErrorQuery: (query) => set({ errorQuery: query }),

  setErrorDomain: (domain) => set({ errorDomain: domain }),

  clearErrorFilters: () => set({ errorQuery: "", errorDomain: "all" }),

  setFlagSubject: (subject) => set({ flagSubject: subject }),

  toggleFlagOverride: (key) =>
    set((state) => {
      const base = effectiveEvaluation(state.flags, {}, key, state.flagSubject);
      const current = state.overrides[key] ?? base.enabled;
      return { overrides: { ...state.overrides, [key]: !current } };
    }),

  clearOverrides: () => set({ overrides: {} }),

  replaceEmptyState: (emptyState) =>
    set((state) => {
      const catalog = new EmptyStateCatalog(state.emptyStates.ordered());
      catalog.register(emptyState, true);
      return { emptyStates: catalog };
    }),

  setStatus: (text, tone = "info") => {
    statusSequence += 1;
    set({ status: { text, tone, sequence: statusSequence } });
  },
}));

export function selectedTour(state: ReleasePolishState): Tour | null {
  return activeTour(state.tours, state.activeTourId);
}

export function selectedEmptyState(
  state: ReleasePolishState,
  surface: EmptySurface,
): EmptyState | null {
  return state.emptyStates.get(surface);
}

export function currentStatus(state: ReleasePolishState): TourStatus | null {
  const tour = selectedTour(state);
  return tour === null ? null : statusFor(state.progress, tour);
}

export function resetStore(): void {
  statusSequence = 0;
  useReleasePolishStore.setState({
    ...defaultReleaseState(),
    status: { text: "Release polish ready", tone: "info", sequence: 0 },
  });
}
