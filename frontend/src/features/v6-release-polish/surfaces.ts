import {
  EMPTY_SURFACES,
  EmptySurface,
  ILLUSTRATION_KINDS,
  IllustrationKind,
  MAX_TITLE_LENGTH,
  SKELETON_KINDS,
  SkeletonKind,
  parseMember,
  requireInt,
  requireKey,
  requireRefKey,
  requireText,
  type ValidationIssue,
  validationIssue,
} from "./types";

export const MAX_BLOCKS = 24;
export const MAX_EMPTY_MESSAGE = 320;
export const ILLUSTRATION_TONES = [
  "accent",
  "success",
  "warning",
  "danger",
  "info",
  "neutral",
] as const;
export type IllustrationTone = (typeof ILLUSTRATION_TONES)[number];

export interface Illustration {
  name: string;
  kind: IllustrationKind;
  glyph: string;
  tone: IllustrationTone;
}

export interface EmptyAction {
  label: string;
  command: string;
  href: string;
}

export interface EmptyState {
  surface: EmptySurface;
  title: string;
  message: string;
  illustration: Illustration;
  primary: EmptyAction | null;
  secondary: EmptyAction | null;
}

export interface SkeletonBlock {
  kind: SkeletonKind;
  width: number;
  height: number;
  lines: number;
  label: string;
}

export interface SkeletonLayout {
  name: string;
  surface: EmptySurface;
  blocks: readonly SkeletonBlock[];
  label: string;
}

function parseTone(raw: unknown): IllustrationTone {
  return parseMember(ILLUSTRATION_TONES, raw, "illustration tone");
}

export function makeIllustration(input: {
  name: string;
  kind?: IllustrationKind | string;
  glyph?: string;
  tone?: IllustrationTone | string;
}): Illustration {
  return {
    name: requireKey(input.name, "illustration name"),
    kind: parseMember(
      ILLUSTRATION_KINDS,
      input.kind ?? IllustrationKind.GLYPH,
      "illustration kind",
    ),
    glyph: requireText(input.glyph ?? "◇", "illustration glyph", 8),
    tone: parseTone(input.tone ?? "accent"),
  };
}

export function describeIllustration(illustration: Illustration): string {
  return `${illustration.kind}:${illustration.glyph} (${illustration.tone})`;
}

export function makeEmptyAction(input: {
  label: string;
  command?: string;
  href?: string;
}): EmptyAction {
  const command =
    input.command === undefined || input.command.length === 0
      ? ""
      : requireRefKey(input.command, "action command");
  let href = "";
  if (input.href !== undefined && input.href.length > 0) {
    href = requireText(input.href, "action href", 384);
    if (!/^(https:\/\/|\/|#)/.test(href)) {
      throw new Error("action href must be https, root-relative or an anchor");
    }
  }
  if (command.length > 0 === href.length > 0) {
    throw new Error("An action needs exactly one of command or href");
  }
  return {
    label: requireText(input.label, "action label", MAX_TITLE_LENGTH),
    command,
    href,
  };
}

export function actionKind(action: EmptyAction): "command" | "href" {
  return action.command.length > 0 ? "command" : "href";
}

export function actionTarget(action: EmptyAction): string {
  return action.command || action.href;
}

export function makeEmptyState(input: {
  surface: EmptySurface | string;
  title: string;
  message: string;
  illustration: Illustration;
  primary?: EmptyAction | null;
  secondary?: EmptyAction | null;
}): EmptyState {
  return {
    surface: parseMember(EMPTY_SURFACES, input.surface, "empty surface"),
    title: requireText(input.title, "empty title", MAX_TITLE_LENGTH),
    message: requireText(input.message, "empty message", MAX_EMPTY_MESSAGE),
    illustration: input.illustration,
    primary: input.primary ?? null,
    secondary: input.secondary ?? null,
  };
}

export function emptyStateFromWire(raw: Record<string, unknown>): EmptyState {
  const illustration = raw.illustration;
  const primary = raw.primary;
  const secondary = raw.secondary;
  return makeEmptyState({
    surface: String(raw.surface ?? ""),
    title: String(raw.title ?? ""),
    message: String(raw.message ?? ""),
    illustration: makeIllustration(
      typeof illustration === "object" && illustration !== null
        ? {
            name: String((illustration as Record<string, unknown>).name ?? ""),
            kind: String(
              (illustration as Record<string, unknown>).kind ??
                IllustrationKind.GLYPH,
            ),
            glyph: String(
              (illustration as Record<string, unknown>).glyph ?? "◇",
            ),
            tone: String(
              (illustration as Record<string, unknown>).tone ?? "accent",
            ),
          }
        : { name: "box" },
    ),
    primary: isActionRecord(primary)
      ? makeEmptyAction({
          label: String(primary.label ?? ""),
          command: String(primary.command ?? ""),
          href: String(primary.href ?? ""),
        })
      : null,
    secondary: isActionRecord(secondary)
      ? makeEmptyAction({
          label: String(secondary.label ?? ""),
          command: String(secondary.command ?? ""),
          href: String(secondary.href ?? ""),
        })
      : null,
  });
}

function isActionRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function emptyStateActions(state: EmptyState): EmptyAction[] {
  return [state.primary, state.secondary].filter(
    (action): action is EmptyAction => action !== null,
  );
}

export class EmptyStateCatalog {
  private readonly states = new Map<EmptySurface, EmptyState>();

  constructor(states: readonly EmptyState[] = []) {
    for (const state of states) this.register(state);
  }

  get size(): number {
    return this.states.size;
  }

  register(state: EmptyState, replace = false): EmptyState {
    if (this.states.has(state.surface) && !replace) {
      throw new Error(`Surface already has an empty state: ${state.surface}`);
    }
    this.states.set(state.surface, state);
    return state;
  }

  unregister(surface: EmptySurface | string): boolean {
    const resolved = parseMember(EMPTY_SURFACES, surface, "empty surface");
    return this.states.delete(resolved);
  }

  get(surface: EmptySurface | string): EmptyState | null {
    const resolved = parseMember(EMPTY_SURFACES, surface, "empty surface");
    return this.states.get(resolved) ?? null;
  }

  require(surface: EmptySurface | string): EmptyState {
    const state = this.get(surface);
    if (state === null)
      throw new Error(`No empty state for surface: ${surface}`);
    return state;
  }

  has(surface: EmptySurface): boolean {
    return this.states.has(surface);
  }

  surfaces(): EmptySurface[] {
    return EMPTY_SURFACES.filter((surface) => this.states.has(surface));
  }

  ordered(): EmptyState[] {
    return this.surfaces().map((surface) => this.require(surface));
  }

  missing(required: readonly EmptySurface[] = EMPTY_SURFACES): EmptySurface[] {
    return required.filter((surface) => !this.states.has(surface));
  }

  actions(): EmptyAction[] {
    const seen = new Map<string, EmptyAction>();
    for (const state of this.ordered()) {
      for (const action of emptyStateActions(state)) {
        const key = `${actionKind(action)}:${actionTarget(action)}`;
        if (!seen.has(key)) seen.set(key, action);
      }
    }
    return [...seen.keys()].sort().map((key) => seen.get(key) as EmptyAction);
  }

  validate(): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    for (const surface of this.missing()) {
      issues.push(
        validationIssue(
          "release.surfaces.missing_empty_state",
          `Surface ${surface} has no empty state`,
          `empty.${surface}`,
        ),
      );
    }
    const targets = new Map<string, string>();
    for (const state of this.ordered()) {
      for (const action of emptyStateActions(state)) {
        const key = `${actionKind(action)}:${actionTarget(action)}`;
        const previous = targets.get(key);
        if (previous !== undefined && previous !== state.surface) {
          issues.push(
            validationIssue(
              "release.surfaces.duplicate_action",
              `Action ${key} is reused by ${previous} and ${state.surface}`,
              `empty.${state.surface}`,
            ),
          );
        }
        targets.set(key, state.surface);
      }
    }
    return issues;
  }
}

export function makeSkeletonBlock(input: {
  kind: SkeletonKind | string;
  width?: number;
  height?: number;
  lines?: number;
  label?: string;
}): SkeletonBlock {
  return {
    kind: parseMember(SKELETON_KINDS, input.kind, "skeleton kind"),
    width: requireInt(input.width ?? 100, "block width", 1, 100),
    height: requireInt(input.height ?? 16, "block height", 1, 640),
    lines: requireInt(input.lines ?? 1, "block lines", 1, 12),
    label:
      input.label === undefined || input.label.length === 0
        ? ""
        : requireText(input.label, "block label", MAX_TITLE_LENGTH),
  };
}

export function blockArea(block: SkeletonBlock): number {
  return block.width * block.height * block.lines;
}

export function makeSkeletonLayout(input: {
  name: string;
  surface: EmptySurface | string;
  blocks: readonly SkeletonBlock[];
  label?: string;
}): SkeletonLayout {
  if (input.blocks.length === 0) {
    throw new Error("A skeleton layout needs at least one block");
  }
  if (input.blocks.length > MAX_BLOCKS) {
    throw new Error(`A skeleton layout supports at most ${MAX_BLOCKS} blocks`);
  }
  return {
    name: requireKey(input.name, "skeleton name"),
    surface: parseMember(EMPTY_SURFACES, input.surface, "empty surface"),
    blocks: [...input.blocks],
    label:
      input.label === undefined || input.label.length === 0
        ? ""
        : requireText(input.label, "skeleton label", MAX_TITLE_LENGTH),
  };
}

export function skeletonFromWire(raw: Record<string, unknown>): SkeletonLayout {
  const blocks = raw.blocks;
  if (!Array.isArray(blocks))
    throw new Error("Skeleton blocks must be a sequence");
  return makeSkeletonLayout({
    name: String(raw.name ?? ""),
    surface: String(raw.surface ?? ""),
    label: String(raw.label ?? ""),
    blocks: blocks
      .filter(
        (block): block is Record<string, unknown> =>
          typeof block === "object" && block !== null,
      )
      .map((block) =>
        makeSkeletonBlock({
          kind: String(block.kind ?? SkeletonKind.BLOCK),
          width: Number(block.width ?? 100),
          height: Number(block.height ?? 16),
          lines: Number(block.lines ?? 1),
          label: String(block.label ?? ""),
        }),
      ),
  });
}

export function skeletonHeight(layout: SkeletonLayout): number {
  return layout.blocks.reduce(
    (total, block) => total + block.height * block.lines,
    0,
  );
}

export function skeletonKinds(layout: SkeletonLayout): SkeletonKind[] {
  const seen = new Set<SkeletonKind>();
  for (const block of layout.blocks) seen.add(block.kind);
  return [...seen];
}

export function describeSkeleton(layout: SkeletonLayout): string {
  const kinds = skeletonKinds(layout).join(", ");
  return `${layout.surface}: ${layout.blocks.length} blocks, ${skeletonHeight(layout)}px (${kinds})`;
}

export class SkeletonLibrary {
  private readonly layouts = new Map<string, SkeletonLayout>();

  constructor(layouts: readonly SkeletonLayout[] = []) {
    for (const layout of layouts) this.register(layout);
  }

  get size(): number {
    return this.layouts.size;
  }

  register(layout: SkeletonLayout, replace = false): SkeletonLayout {
    if (this.layouts.has(layout.name) && !replace) {
      throw new Error(`Duplicate skeleton: ${layout.name}`);
    }
    this.layouts.set(layout.name, layout);
    return layout;
  }

  unregister(name: string): boolean {
    return this.layouts.delete(name);
  }

  get(name: string): SkeletonLayout | null {
    return this.layouts.get(name) ?? null;
  }

  require(name: string): SkeletonLayout {
    const layout = this.get(name);
    if (layout === null) throw new Error(`Unknown skeleton: ${name}`);
    return layout;
  }

  has(name: string): boolean {
    return this.layouts.has(name);
  }

  names(): string[] {
    return [...this.layouts.keys()].sort();
  }

  ordered(): SkeletonLayout[] {
    return this.names().map((name) => this.require(name));
  }

  bySurface(surface: EmptySurface | string): SkeletonLayout[] {
    const resolved = parseMember(EMPTY_SURFACES, surface, "empty surface");
    return this.ordered().filter((layout) => layout.surface === resolved);
  }

  validate(): ValidationIssue[] {
    const issues: ValidationIssue[] = [];
    for (const layout of this.ordered()) {
      const widths = new Set(
        layout.blocks
          .filter((block) => block.kind === SkeletonKind.TEXT)
          .map((block) => block.width),
      );
      if (widths.size > 3) {
        issues.push(
          validationIssue(
            "release.surfaces.skeleton_too_varied",
            "Text blocks should use at most three widths",
            layout.name,
          ),
        );
      }
    }
    return issues;
  }
}

const state = (
  surface: EmptySurface,
  title: string,
  message: string,
  illustration: Illustration,
  primary: EmptyAction | null,
  secondary: EmptyAction | null = null,
): EmptyState => ({
  surface,
  title,
  message,
  illustration,
  primary,
  secondary,
});

export const DEFAULT_EMPTY_STATES: readonly EmptyState[] = [
  state(
    EmptySurface.NOTES,
    "No notes yet",
    "Start a note for your next engagement, CTF challenge or idea.",
    makeIllustration({ name: "notebook", glyph: "✎" }),
    makeEmptyAction({ label: "New note", command: "note.create" }),
    makeEmptyAction({ label: "Read the guide", href: "#docs" }),
  ),
  state(
    EmptySurface.FINDINGS,
    "No findings recorded",
    "Findings capture impact, severity and the evidence behind a bug.",
    makeIllustration({ name: "shield", glyph: "⚑", tone: "warning" }),
    makeEmptyAction({ label: "Add finding", command: "finding.create" }),
  ),
  state(
    EmptySurface.EVIDENCE,
    "No evidence attached",
    "Attach screenshots, payloads and logs to back your findings.",
    makeIllustration({ name: "paperclip", glyph: "⌘", tone: "info" }),
    makeEmptyAction({ label: "Attach evidence", command: "evidence.attach" }),
  ),
  state(
    EmptySurface.GRAPH,
    "The graph is empty",
    "Link entities to see how notes, findings and evidence connect.",
    makeIllustration({
      name: "nodes",
      kind: IllustrationKind.OUTLINE,
      glyph: "◎",
    }),
    makeEmptyAction({ label: "Create a link", command: "graph.link" }),
  ),
  state(
    EmptySurface.SEARCH,
    "No matches",
    "Try a broader query, or clear filters to search everything.",
    makeIllustration({ name: "magnifier", glyph: "⌕", tone: "neutral" }),
    makeEmptyAction({ label: "Clear filters", command: "search.clear" }),
  ),
  state(
    EmptySurface.REPORTS,
    "No reports drafted",
    "Assemble findings into a report and export it in one step.",
    makeIllustration({ name: "document", glyph: "▤" }),
    makeEmptyAction({ label: "New report", command: "report.create" }),
  ),
  state(
    EmptySurface.ACTIVITY,
    "Nothing happened yet",
    "Every change in RedScribe lands here as a replayable event.",
    makeIllustration({ name: "pulse", glyph: "∿", tone: "neutral" }),
    makeEmptyAction({ label: "Open the vault", command: "vault.open" }),
  ),
  state(
    EmptySurface.PLAYBOOKS,
    "No playbooks installed",
    "Playbooks turn a checklist into a repeatable, recorded workflow.",
    makeIllustration({ name: "route", glyph: "⇢", tone: "success" }),
    makeEmptyAction({ label: "Browse playbooks", command: "playbook.browse" }),
  ),
  state(
    EmptySurface.FLAGS,
    "No feature flags",
    "Define a flag to roll a feature out gradually and reversibly.",
    makeIllustration({ name: "toggle", glyph: "◐" }),
    makeEmptyAction({ label: "Define a flag", command: "flag.create" }),
  ),
  state(
    EmptySurface.TOURS,
    "All caught up",
    "You have finished every onboarding tour available right now.",
    makeIllustration({ name: "checklist", glyph: "✓", tone: "success" }),
    makeEmptyAction({ label: "Replay a tour", command: "tour.replay" }),
  ),
];

export function defaultEmptyCatalog(): EmptyStateCatalog {
  return new EmptyStateCatalog(DEFAULT_EMPTY_STATES);
}

export const DEFAULT_SKELETONS: readonly SkeletonLayout[] = [
  makeSkeletonLayout({
    name: "notes_list",
    surface: EmptySurface.NOTES,
    label: "Loading notes",
    blocks: [
      makeSkeletonBlock({ kind: SkeletonKind.CARD, width: 100, height: 72 }),
      makeSkeletonBlock({
        kind: SkeletonKind.TEXT,
        width: 90,
        height: 12,
        lines: 2,
      }),
      makeSkeletonBlock({ kind: SkeletonKind.TEXT, width: 60, height: 12 }),
    ],
  }),
  makeSkeletonLayout({
    name: "findings_table",
    surface: EmptySurface.FINDINGS,
    label: "Loading findings",
    blocks: [
      makeSkeletonBlock({
        kind: SkeletonKind.TABLE,
        width: 100,
        height: 28,
        lines: 5,
      }),
      makeSkeletonBlock({ kind: SkeletonKind.TEXT, width: 40, height: 12 }),
    ],
  }),
  makeSkeletonLayout({
    name: "graph_canvas",
    surface: EmptySurface.GRAPH,
    label: "Laying out the graph",
    blocks: [
      makeSkeletonBlock({ kind: SkeletonKind.CHART, width: 100, height: 220 }),
      makeSkeletonBlock({ kind: SkeletonKind.TEXT, width: 50, height: 12 }),
    ],
  }),
  makeSkeletonLayout({
    name: "search_results",
    surface: EmptySurface.SEARCH,
    label: "Searching",
    blocks: [
      makeSkeletonBlock({
        kind: SkeletonKind.TEXT,
        width: 70,
        height: 14,
        lines: 3,
      }),
      makeSkeletonBlock({
        kind: SkeletonKind.LIST,
        width: 100,
        height: 20,
        lines: 4,
      }),
    ],
  }),
  makeSkeletonLayout({
    name: "activity_feed",
    surface: EmptySurface.ACTIVITY,
    label: "Loading activity",
    blocks: [
      makeSkeletonBlock({ kind: SkeletonKind.AVATAR, width: 12, height: 12 }),
      makeSkeletonBlock({
        kind: SkeletonKind.TEXT,
        width: 80,
        height: 12,
        lines: 3,
      }),
      makeSkeletonBlock({ kind: SkeletonKind.BLOCK, width: 100, height: 8 }),
      makeSkeletonBlock({
        kind: SkeletonKind.LIST,
        width: 100,
        height: 18,
        lines: 3,
      }),
    ],
  }),
];

export function defaultSkeletonLibrary(): SkeletonLibrary {
  return new SkeletonLibrary(DEFAULT_SKELETONS);
}

export function describeEmptyState(state: EmptyState): string {
  const target = state.primary === null ? "-" : actionTarget(state.primary);
  return `[${state.surface}] ${state.title} -> ${target}`;
}

export function groupStatesByTone(
  states: readonly EmptyState[],
): Record<string, EmptyState[]> {
  const groups: Record<string, EmptyState[]> = {};
  for (const state of states) {
    const tone = state.illustration.tone;
    groups[tone] = [...(groups[tone] ?? []), state];
  }
  return Object.fromEntries(
    Object.entries(groups)
      .sort(([left], [right]) => left.localeCompare(right))
      .map(([tone, entries]) => [
        tone,
        [...entries].sort((left, right) =>
          left.surface.localeCompare(right.surface),
        ),
      ]),
  );
}
