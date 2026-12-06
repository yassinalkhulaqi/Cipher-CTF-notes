import {
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";

import {
  DETAIL_TABS,
  type DetailTab,
  type DialogTarget,
  type GroupBy,
  type ScopeDraft,
  type ScopeDraftField,
  dialogTitle,
  detailTabLabel,
  scopeDraftErrors,
} from "./state";
import {
  formatActivityLine,
  formatBytes,
  formatCount,
  formatDigestLine,
  formatMilestoneLine,
  formatObjectiveLine,
  formatOwner,
  formatPercent,
  formatReportLine,
  formatScopeValue,
  formatTick,
  formatTransitionLine,
  priorityName,
  priorityRank,
  stateLabel,
  truncate,
} from "./format";
import {
  EngagementKind,
  EngagementState,
  MilestoneState,
  ObjectiveStatus,
  Priority,
  type ActivityEntry,
  type Engagement,
  type EngagementDigest,
  type EngagementQuery,
  type EvidenceRef,
  type Milestone,
  type Objective,
  type ReportLink,
  type ScopeEntry,
  type StateTransition,
  coerceKind,
  coercePriority,
  coerceState,
  evidenceDisplayName,
  evidenceHasHash,
  kindLabel,
  milestoneStateLabel,
  objectiveStatusLabel,
  priorityLabel,
  reportIsFinal,
  scopeKindDescription,
  scopeKindLabel,
  stateDescription,
  validKinds,
  validMilestoneStates,
  validObjectiveStatuses,
  validPriorities,
  validScopeKinds,
  validStates,
} from "./types";

export interface ChipProps {
  readonly state: EngagementState;
  readonly count?: number;
  readonly compact?: boolean;
}

export interface PriorityChipProps {
  readonly priority: Priority;
  readonly compact?: boolean;
}

export interface TagListProps {
  readonly tags: readonly string[];
  readonly maximum?: number;
}

export interface EngagementCardProps {
  readonly engagement: Engagement;
  readonly digest: EngagementDigest;
  readonly selected: boolean;
  readonly focused?: boolean;
  readonly onSelect: (id: string) => void;
  readonly onOpen: (id: string) => void;
  readonly onFocusCard: (id: string) => void;
}

export interface BoardColumnProps {
  readonly state: EngagementState;
  readonly engagements: readonly Engagement[];
  readonly digests: Readonly<Record<string, EngagementDigest>>;
  readonly selectedId: string | null;
  readonly focusedId: string | null;
  readonly onSelect: (id: string) => void;
  readonly onOpen: (id: string) => void;
  readonly onFocusCard: (id: string) => void;
}

export interface BoardProps {
  readonly columns: readonly {
    readonly state: EngagementState;
    readonly engagements: readonly Engagement[];
  }[];
  readonly digests: Readonly<Record<string, EngagementDigest>>;
  readonly selectedId: string | null;
  readonly focusedId: string | null;
  readonly onSelect: (id: string) => void;
  readonly onOpen: (id: string) => void;
  readonly onFocusCard: (id: string) => void;
}

export interface ScopeEditorProps {
  readonly draft: ScopeDraft;
  readonly entries: readonly ScopeEntry[];
  readonly onDraftChange: (field: ScopeDraftField, value: string) => void;
  readonly onAdd: () => void;
  readonly onRemove: (id: string) => void;
  readonly onReset: () => void;
}

export interface ObjectiveListProps {
  readonly objectives: readonly Objective[];
  readonly currentTick: number;
  readonly onStatusChange: (
    objectiveId: string,
    status: ObjectiveStatus,
  ) => void;
}

export interface MilestoneRailProps {
  readonly milestones: readonly Milestone[];
  readonly currentTick: number;
  readonly onStateChange: (milestoneId: string, state: MilestoneState) => void;
}

export interface ActivityTimelineProps {
  readonly entries: readonly ActivityEntry[];
  readonly transitions: readonly StateTransition[];
  readonly limit?: number;
}

export interface DetailPaneProps {
  readonly engagement: Engagement;
  readonly digest: EngagementDigest;
  readonly tab: DetailTab;
  readonly scopeDraft: ScopeDraft;
  readonly onTabChange: (tab: DetailTab) => void;
  readonly onClose: () => void;
  readonly currentTick: number;
  readonly onScopeDraftChange: (field: ScopeDraftField, value: string) => void;
  readonly onAddScope: () => void;
  readonly onRemoveScope: (id: string) => void;
  readonly onObjectiveStatus: (
    objectiveId: string,
    status: ObjectiveStatus,
  ) => void;
  readonly onMilestoneState: (
    milestoneId: string,
    state: MilestoneState,
  ) => void;
  readonly onTransition: () => void;
}

export interface FilterBarProps {
  readonly query: EngagementQuery;
  readonly tags: readonly string[];
  readonly owners: readonly string[];
  readonly groupBy: GroupBy;
  readonly counts: Readonly<Record<EngagementState, number>>;
  readonly onSearch: (value: string) => void;
  readonly onToggleState: (state: EngagementState) => void;
  readonly onToggleKind: (kind: EngagementKind) => void;
  readonly onTogglePriority: (priority: Priority) => void;
  readonly onToggleTag: (tag: string) => void;
  readonly onSort: (value: EngagementQuery["sort"]) => void;
  readonly onDirection: (value: EngagementQuery["direction"]) => void;
  readonly onGroupBy: (value: GroupBy) => void;
  readonly onReset: () => void;
}

export interface EmptyBoardProps {
  readonly filtered: boolean;
  readonly onReset: () => void;
  readonly onCreate: () => void;
}

export interface DialogProps {
  readonly open: boolean;
  readonly target: Exclude<DialogTarget, null>;
  readonly onClose: () => void;
  readonly children: ReactNode;
  readonly description?: string;
}

export interface StatusBarProps {
  readonly text: string;
  readonly notice: string;
  readonly canUndo: boolean;
  readonly canRedo: boolean;
  readonly onUndo: () => void;
  readonly onRedo: () => void;
}

export function stateChipTone(state: EngagementState): string {
  switch (state) {
    case EngagementState.DRAFT:
      return "neutral";
    case EngagementState.ACTIVE:
      return "accent";
    case EngagementState.PAUSED:
      return "warning";
    case EngagementState.REPORTING:
      return "info";
    case EngagementState.CLOSED:
      return "success";
    case EngagementState.ARCHIVED:
      return "muted";
    default:
      return "neutral";
  }
}

export function priorityChipTone(priority: Priority): string {
  switch (priority) {
    case Priority.LOW:
      return "muted";
    case Priority.MEDIUM:
      return "info";
    case Priority.HIGH:
      return "warning";
    case Priority.CRITICAL:
      return "danger";
    default:
      return "muted";
  }
}

export function objectiveChipTone(status: ObjectiveStatus): string {
  switch (status) {
    case ObjectiveStatus.PLANNED:
      return "neutral";
    case ObjectiveStatus.ACTIVE:
      return "accent";
    case ObjectiveStatus.BLOCKED:
      return "danger";
    case ObjectiveStatus.DONE:
      return "success";
    case ObjectiveStatus.SKIPPED:
      return "muted";
    default:
      return "neutral";
  }
}

export function milestoneTone(state: MilestoneState): string {
  switch (state) {
    case MilestoneState.UPCOMING:
      return "neutral";
    case MilestoneState.DUE:
      return "warning";
    case MilestoneState.COMPLETE:
      return "success";
    case MilestoneState.MISSED:
      return "danger";
    default:
      return "neutral";
  }
}

export function chipClass(tone: string, compact = false): string {
  return `v6-el-chip v6-el-chip--${tone}${compact ? " v6-el-chip--compact" : ""}`;
}

export function cardKeyAction(
  key: string,
  shiftKey = false,
): "open" | "select" | "next" | "previous" | "close" | null {
  switch (key) {
    case "Enter":
      return "open";
    case " ":
    case "Spacebar":
      return "select";
    case "ArrowRight":
      return shiftKey ? "next" : null;
    case "ArrowLeft":
      return shiftKey ? "previous" : null;
    case "Escape":
      return "close";
    default:
      return null;
  }
}

export function tabKeyAction(
  key: string,
  index: number,
  length: number,
): number | null {
  if (length <= 0) return null;
  switch (key) {
    case "ArrowRight":
      return (index + 1) % length;
    case "ArrowLeft":
      return (index - 1 + length) % length;
    case "Home":
      return 0;
    case "End":
      return length - 1;
    default:
      return null;
  }
}

export function dialogKeyAction(key: string): "close" | "trap" | null {
  if (key === "Escape") return "close";
  if (key === "Tab") return "trap";
  return null;
}

export function cardAriaLabel(
  engagement: Engagement,
  digest: EngagementDigest,
): string {
  return `${stateLabel(engagement.state)} ${engagement.title}, ${kindLabel(engagement.kind)}, ${digest.doneCount} of ${digest.objectiveCount} objectives done, risk ${digest.riskScore}`;
}

export function columnAriaLabel(state: EngagementState, count: number): string {
  return `${stateLabel(state)} column, ${count} ${count === 1 ? "engagement" : "engagements"}`;
}

export function filterChipLabel(kind: string, value: string): string {
  return `${kind}: ${value}`;
}

export function scopeFieldLabel(field: ScopeDraftField): string {
  switch (field) {
    case "kind":
      return "Scope kind";
    case "value":
      return "Scope value";
    case "description":
      return "Description";
    case "priority":
      return "Priority";
    case "includes":
      return "Included targets";
    case "excludes":
      return "Excluded targets";
    default:
      return "Field";
  }
}

export function objectiveActionLabel(status: ObjectiveStatus): string {
  return `Set status to ${objectiveStatusLabel(status)}`;
}

export function milestoneActionLabel(state: MilestoneState): string {
  return `Set milestone to ${milestoneStateLabel(state)}`;
}

export function detailTabAriaLabel(tab: DetailTab, selected: boolean): string {
  return `${detailTabLabel(tab)}${selected ? ", current tab" : ""}`;
}

export function evidenceAriaLabel(item: EvidenceRef): string {
  return `${item.kind} ${evidenceDisplayName(item)}, ${evidenceHasHash(item) ? "hash verified" : "hash missing"}`;
}

export function reportAriaLabel(item: ReportLink): string {
  return `${item.title}, ${item.status}${reportIsFinal(item) ? ", final" : ""}`;
}

export function activityAriaLabel(item: ActivityEntry): string {
  return `${formatTick(item.tick)} ${item.action} by ${item.actor}`;
}

export function timelineBucketSize(count: number): number {
  if (count < 8) return count;
  if (count < 30) return 6;
  return 12;
}

export function groupTimeline<T>(
  items: readonly T[],
  size: number,
): readonly (readonly T[])[] {
  const width = Math.max(1, size);
  const groups: T[][] = [];
  for (let index = 0; index < items.length; index += width) {
    groups.push(items.slice(index, index + width));
  }
  return groups;
}

export function dialogInitialFocus(
  target: Exclude<DialogTarget, null>,
): string {
  switch (target) {
    case "scope":
      return "input";
    case "transition":
      return "select";
    case "new":
      return "input";
    case "confirm":
      return "button";
    default:
      return "button";
  }
}

export function dialogHelpText(target: Exclude<DialogTarget, null>): string {
  switch (target) {
    case "scope":
      return "Add an explicitly authorized target. Exclusions take precedence.";
    case "transition":
      return "Transitions are audited. Forced changes require review.";
    case "new":
      return "Create a draft. Scope and owner are required before activation.";
    case "confirm":
      return "This action changes the engagement record.";
    default:
      return "";
  }
}

export function boardHelpText(): string {
  return "Use Shift plus Left or Right to move between cards. Enter opens the detail pane.";
}

export function filterSummary(count: number, total: number): string {
  return `${count} of ${total} ${total === 1 ? "filter" : "filters"} active`;
}

export function cardProgressWidth(digest: EngagementDigest): number {
  return Math.max(0, Math.min(100, Math.round(digest.progress * 100)));
}

export function emptyBoardMessage(filtered: boolean): string {
  return filtered
    ? "No engagements match the current filters."
    : "No engagements yet. Create the first one to begin.";
}

export function scopeErrorText(draft: ScopeDraft): string {
  const errors = scopeDraftErrors(draft);
  return errors.length === 0 ? "" : errors.join(". ");
}

export function chipCountText(count: number | undefined): string {
  return count === undefined ? "" : String(count);
}

export function stateChipId(prefix: string, state: EngagementState): string {
  return `${prefix}-state-${state}`;
}

export function priorityChipId(prefix: string, priority: Priority): string {
  return `${prefix}-priority-${priority}`;
}

export function StateChip({ state, count, compact = false }: ChipProps) {
  const tone = stateChipTone(state);
  const label = stateLabel(state);
  return (
    <span
      className={chipClass(tone, compact)}
      data-state={state}
      data-tone={tone}
      title={stateDescription(state)}
    >
      <span className="v6-el-chip__dot" aria-hidden="true" />
      <span className="v6-el-chip__label">{label}</span>
      {count === undefined ? null : (
        <span className="v6-el-chip__count" aria-label={`${count} engagements`}>
          {chipCountText(count)}
        </span>
      )}
    </span>
  );
}

export function PriorityChip({ priority, compact = false }: PriorityChipProps) {
  const tone = priorityChipTone(priority);
  return (
    <span
      className={chipClass(tone, compact)}
      data-priority={priority}
      data-rank={priorityRank(priority)}
    >
      <span className="v6-el-chip__label">{priorityLabel(priority)}</span>
      <span className="v6-el-chip__rank" aria-hidden="true">
        {priorityRank(priority)}
      </span>
    </span>
  );
}

export function TagList({ tags, maximum = 3 }: TagListProps) {
  if (tags.length === 0) {
    return <span className="v6-el-tags v6-el-tags--empty">no tags</span>;
  }
  const visible = tags.slice(0, maximum);
  const hidden = tags.length - visible.length;
  return (
    <ul className="v6-el-tags" aria-label="Tags">
      {visible.map((tag) => (
        <li className="v6-el-tags__item" key={tag}>
          <span className="v6-el-tags__hash" aria-hidden="true">
            #
          </span>
          {tag}
        </li>
      ))}
      {hidden > 0 ? (
        <li className="v6-el-tags__more" aria-label={`${hidden} more tags`}>
          +{hidden}
        </li>
      ) : null}
    </ul>
  );
}

export function EngagementCard({
  engagement,
  digest,
  selected,
  focused = false,
  onSelect,
  onOpen,
  onFocusCard,
}: EngagementCardProps) {
  const descriptionId = `v6-card-desc-${engagement.id}`;
  const handleKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const action = cardKeyAction(event.key, event.shiftKey);
    if (action === "open") {
      event.preventDefault();
      onOpen(engagement.id);
    } else if (action === "select") {
      event.preventDefault();
      onSelect(engagement.id);
    } else if (action === "next" || action === "previous") {
      event.preventDefault();
      onFocusCard(engagement.id);
    }
  };
  return (
    <article
      className={`v6-el-card${selected ? " v6-el-card--selected" : ""}${focused ? " v6-el-card--focused" : ""}`}
      data-state={engagement.state}
      data-kind={engagement.kind}
      role="option"
      aria-selected={selected}
      aria-label={cardAriaLabel(engagement, digest)}
      aria-describedby={descriptionId}
      tabIndex={focused || selected ? 0 : -1}
      onKeyDown={handleKeyDown}
      onFocus={() => onFocusCard(engagement.id)}
      onClick={() => onSelect(engagement.id)}
      onDoubleClick={() => onOpen(engagement.id)}
    >
      <div className="v6-el-card__top">
        <StateChip state={engagement.state} compact />
        <span className="v6-el-card__kind">{kindLabel(engagement.kind)}</span>
        <span className="v6-el-card__rev">r{engagement.revision}</span>
      </div>
      <h4 className="v6-el-card__title">{truncate(engagement.title, 56)}</h4>
      <p className="v6-el-card__owner">{formatOwner(engagement.owner)}</p>
      <p className="v6-el-card__desc" id={descriptionId}>
        {truncate(engagement.description, 96)}
      </p>
      <TagList tags={engagement.tags} maximum={3} />
      <div className="v6-el-card__progress">
        <div
          className="v6-el-card__progress-track"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={cardProgressWidth(digest)}
          aria-label="Objective completion"
        >
          <span
            className="v6-el-card__progress-fill"
            style={{ width: `${cardProgressWidth(digest)}%` }}
          />
        </div>
        <span className="v6-el-card__progress-text">
          {formatPercent(digest.progress)}
        </span>
      </div>
      <div className="v6-el-card__meta">
        <span className="v6-el-card__meta-item">
          {formatCount(digest.findingCount)} findings
        </span>
        <span className="v6-el-card__meta-item">
          {formatCount(digest.highSeverityCount)} urgent
        </span>
        <span className="v6-el-card__meta-item" data-risk={digest.riskScore}>
          risk {digest.riskScore}
        </span>
      </div>
      <div className="v6-el-card__tick">
        {formatTick(engagement.updatedTick)}
      </div>
    </article>
  );
}

export function BoardColumn({
  state,
  engagements,
  digests,
  selectedId,
  focusedId,
  onSelect,
  onOpen,
  onFocusCard,
}: BoardColumnProps) {
  const headingId = stateChipId("v6-column", state);
  return (
    <section
      className={`v6-el-column v6-el-column--${stateChipTone(state)}`}
      aria-labelledby={headingId}
      data-state={state}
    >
      <header className="v6-el-column__header">
        <h3 className="v6-el-column__title" id={headingId}>
          <StateChip state={state} count={engagements.length} />
        </h3>
        <span className="v6-el-column__hint" aria-hidden="true">
          {formatCount(engagements.length)}
        </span>
      </header>
      <div
        className="v6-el-column__body"
        role="listbox"
        aria-label={columnAriaLabel(state, engagements.length)}
        aria-orientation="vertical"
      >
        {engagements.map((engagement) => {
          const digest = digests[engagement.id];
          if (!digest) return null;
          return (
            <EngagementCard
              key={engagement.id}
              engagement={engagement}
              digest={digest}
              selected={selectedId === engagement.id}
              focused={focusedId === engagement.id}
              onSelect={onSelect}
              onOpen={onOpen}
              onFocusCard={onFocusCard}
            />
          );
        })}
      </div>
    </section>
  );
}

export function Board({
  columns,
  digests,
  selectedId,
  focusedId,
  onSelect,
  onOpen,
  onFocusCard,
}: BoardProps) {
  return (
    <div className="v6-el-board" role="group" aria-label="Engagement board">
      {columns.map((column) => (
        <BoardColumn
          key={column.state}
          state={column.state}
          engagements={column.engagements}
          digests={digests}
          selectedId={selectedId}
          focusedId={focusedId}
          onSelect={onSelect}
          onOpen={onOpen}
          onFocusCard={onFocusCard}
        />
      ))}
    </div>
  );
}

export function ScopeEditor({
  draft,
  entries,
  onDraftChange,
  onAdd,
  onRemove,
  onReset,
}: ScopeEditorProps) {
  const errorText = scopeErrorText(draft);
  const errorId = "v6-scope-error";
  return (
    <form
      className="v6-el-scope"
      onSubmit={(event) => {
        event.preventDefault();
        if (errorText.length === 0) onAdd();
      }}
      aria-label="Scope editor"
    >
      <fieldset className="v6-el-scope__fieldset">
        <legend className="v6-el-scope__legend">Authorized target</legend>
        <div className="v6-el-scope__grid">
          <label className="v6-el-field" htmlFor="v6-scope-kind">
            <span className="v6-el-field__label">
              {scopeFieldLabel("kind")}
            </span>
            <select
              id="v6-scope-kind"
              className="v6-el-field__control"
              value={draft.kind}
              onChange={(event) => onDraftChange("kind", event.target.value)}
            >
              {validScopeKinds().map((kind) => (
                <option key={kind} value={kind}>
                  {scopeKindLabel(kind)} — {scopeKindDescription(kind)}
                </option>
              ))}
            </select>
          </label>
          <label className="v6-el-field" htmlFor="v6-scope-value">
            <span className="v6-el-field__label">
              {scopeFieldLabel("value")}
            </span>
            <input
              id="v6-scope-value"
              className="v6-el-field__control"
              value={draft.value}
              onChange={(event) => onDraftChange("value", event.target.value)}
              placeholder="example.com"
              aria-invalid={draft.value.length === 0}
              aria-describedby={errorId}
              required
            />
          </label>
          <label className="v6-el-field" htmlFor="v6-scope-priority">
            <span className="v6-el-field__label">
              {scopeFieldLabel("priority")}
            </span>
            <select
              id="v6-scope-priority"
              className="v6-el-field__control"
              value={draft.priority}
              onChange={(event) =>
                onDraftChange("priority", event.target.value)
              }
            >
              {validPriorities().map((priority) => (
                <option key={priority} value={priority}>
                  {priorityLabel(priority)}
                </option>
              ))}
            </select>
          </label>
          <label
            className="v6-el-field v6-el-field--wide"
            htmlFor="v6-scope-description"
          >
            <span className="v6-el-field__label">
              {scopeFieldLabel("description")}
            </span>
            <input
              id="v6-scope-description"
              className="v6-el-field__control"
              value={draft.description}
              onChange={(event) =>
                onDraftChange("description", event.target.value)
              }
              placeholder="Why this target is in scope"
            />
          </label>
          <label className="v6-el-field" htmlFor="v6-scope-includes">
            <span className="v6-el-field__label">
              {scopeFieldLabel("includes")}
            </span>
            <input
              id="v6-scope-includes"
              className="v6-el-field__control"
              value={draft.includes}
              onChange={(event) =>
                onDraftChange("includes", event.target.value)
              }
              placeholder="api.example.com, staging.example.com"
            />
          </label>
          <label className="v6-el-field" htmlFor="v6-scope-excludes">
            <span className="v6-el-field__label">
              {scopeFieldLabel("excludes")}
            </span>
            <input
              id="v6-scope-excludes"
              className="v6-el-field__control"
              value={draft.excludes}
              onChange={(event) =>
                onDraftChange("excludes", event.target.value)
              }
              placeholder="production.example.com"
            />
          </label>
        </div>
      </fieldset>
      <p className="v6-el-scope__error" id={errorId} role="alert">
        {errorText}
      </p>
      <div className="v6-el-scope__actions">
        <button className="v6-el-button v6-el-button--primary" type="submit">
          Add scope entry
        </button>
        <button
          className="v6-el-button v6-el-button--ghost"
          type="button"
          onClick={onReset}
        >
          Reset draft
        </button>
      </div>
      <ul className="v6-el-scope__list" aria-label="Scope entries">
        {entries.map((entry) => (
          <li className="v6-el-scope__entry" key={entry.id}>
            <PriorityChip priority={entry.priority} compact />
            <span className="v6-el-scope__entry-kind">
              {scopeKindLabel(entry.kind)}
            </span>
            <span className="v6-el-scope__entry-value">{entry.value}</span>
            <span className="v6-el-scope__entry-note">
              {formatScopeValue(entry)}
            </span>
            <button
              className="v6-el-button v6-el-button--danger v6-el-button--tiny"
              type="button"
              onClick={() => onRemove(entry.id)}
              aria-label={`Remove scope entry ${entry.value}`}
            >
              Remove
            </button>
          </li>
        ))}
      </ul>
    </form>
  );
}

export function ObjectiveList({
  objectives,
  currentTick,
  onStatusChange,
}: ObjectiveListProps) {
  const done = objectives.filter(
    (item) => item.status === ObjectiveStatus.DONE,
  ).length;
  if (objectives.length === 0) {
    return <p className="v6-el-empty-inline">No objectives planned yet.</p>;
  }
  return (
    <div className="v6-el-objectives">
      <div className="v6-el-objectives__summary">
        <span className="v6-el-objectives__count">
          {done}/{objectives.length} done
        </span>
        <div
          className="v6-el-objectives__meter"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={objectives.length}
          aria-valuenow={done}
          aria-label="Objectives completed"
        >
          <span style={{ width: `${(done / objectives.length) * 100}%` }} />
        </div>
      </div>
      <ul className="v6-el-objectives__list" aria-label="Objectives">
        {objectives.map((objective) => (
          <li
            className={`v6-el-objectives__item v6-el-objectives__item--${objectiveChipTone(objective.status)}`}
            key={objective.id}
            data-status={objective.status}
          >
            <span
              className={`v6-el-chip v6-el-chip--${objectiveChipTone(objective.status)} v6-el-chip--compact`}
            >
              {objectiveStatusLabel(objective.status)}
            </span>
            <div className="v6-el-objectives__body">
              <span className="v6-el-objectives__title">{objective.title}</span>
              <span className="v6-el-objectives__detail">
                {formatObjectiveLine(objective)}
              </span>
              {objective.blockedReason.length > 0 ? (
                <span className="v6-el-objectives__blocked">
                  {objective.blockedReason}
                </span>
              ) : null}
            </div>
            <PriorityChip priority={objective.priority} compact />
            <span className="v6-el-objectives__due">
              {objective.dueTick === null
                ? "no due tick"
                : `due ${formatTick(objective.dueTick)}`}
            </span>
            <div
              className="v6-el-objectives__actions"
              role="group"
              aria-label={`Objective ${objective.title} status`}
            >
              {validObjectiveStatuses().map((status) => (
                <button
                  key={status}
                  type="button"
                  className={`v6-el-button v6-el-button--tiny${status === objective.status ? " v6-el-button--pressed" : ""}`}
                  aria-pressed={status === objective.status}
                  aria-label={objectiveActionLabel(status)}
                  onClick={() => onStatusChange(objective.id, status)}
                >
                  {objectiveStatusLabel(status)}
                </button>
              ))}
            </div>
            <span className="v6-el-objectives__age">
              {currentTick - objective.createdTick} ticks
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function MilestoneRail({
  milestones,
  currentTick,
  onStateChange,
}: MilestoneRailProps) {
  if (milestones.length === 0) {
    return <p className="v6-el-empty-inline">No milestones scheduled.</p>;
  }
  return (
    <ol className="v6-el-milestones" aria-label="Milestone schedule">
      {milestones.map((milestone) => (
        <li
          className={`v6-el-milestones__item v6-el-milestones__item--${milestoneTone(milestone.state)}`}
          key={milestone.id}
          data-state={milestone.state}
        >
          <span className="v6-el-milestones__node" aria-hidden="true" />
          <div className="v6-el-milestones__body">
            <span className="v6-el-milestones__title">{milestone.title}</span>
            <time
              className="v6-el-milestones__due"
              dateTime={`T${milestone.dueTick}`}
            >
              {formatMilestoneLine(milestone, currentTick)}
            </time>
          </div>
          <div
            className="v6-el-milestones__actions"
            role="group"
            aria-label={`Milestone ${milestone.title} state`}
          >
            {validMilestoneStates().map((state) => (
              <button
                key={state}
                type="button"
                className={`v6-el-button v6-el-button--tiny${state === milestone.state ? " v6-el-button--pressed" : ""}`}
                aria-pressed={state === milestone.state}
                aria-label={milestoneActionLabel(state)}
                onClick={() => onStateChange(milestone.id, state)}
              >
                {milestoneStateLabel(state)}
              </button>
            ))}
          </div>
        </li>
      ))}
    </ol>
  );
}

export function ActivityTimeline({
  entries,
  transitions,
  limit = 20,
}: ActivityTimelineProps) {
  const combined = [...entries, ...transitions].sort((left, right) => {
    const leftTick = "tick" in left ? left.tick : 0;
    const rightTick = "tick" in right ? right.tick : 0;
    return rightTick - leftTick;
  });
  const visible = combined.slice(0, Math.max(1, limit));
  const groups = groupTimeline(visible, timelineBucketSize(visible.length));
  if (visible.length === 0) {
    return <p className="v6-el-empty-inline">No activity recorded yet.</p>;
  }
  return (
    <div className="v6-el-timeline" aria-label="Activity timeline">
      {groups.map((group, groupIndex) => (
        <ol className="v6-el-timeline__group" key={`group-${groupIndex}`}>
          {group.map((item) => {
            const isTransition = "toState" in item;
            const tick = "tick" in item ? item.tick : 0;
            const label = isTransition
              ? formatTransitionLine(item)
              : formatActivityLine(item);
            return (
              <li
                className={`v6-el-timeline__entry v6-el-timeline__entry--${isTransition ? "transition" : "activity"}`}
                key={item.id}
                aria-label={isTransition ? label : activityAriaLabel(item)}
              >
                <time className="v6-el-timeline__tick" dateTime={`T${tick}`}>
                  {formatTick(tick)}
                </time>
                <span className="v6-el-timeline__marker" aria-hidden="true" />
                <span className="v6-el-timeline__text">{label}</span>
                {"forced" in item && item.forced ? (
                  <span className="v6-el-timeline__flag">forced</span>
                ) : null}
              </li>
            );
          })}
        </ol>
      ))}
    </div>
  );
}

function DetailOverview({
  engagement,
  digest,
  onTransition,
}: {
  readonly engagement: Engagement;
  readonly digest: EngagementDigest;
  readonly onTransition: () => void;
}) {
  return (
    <div className="v6-el-overview">
      <dl className="v6-el-overview__grid">
        <div className="v6-el-overview__cell">
          <dt>State</dt>
          <dd>
            <StateChip state={engagement.state} />
          </dd>
        </div>
        <div className="v6-el-overview__cell">
          <dt>Kind</dt>
          <dd>{kindLabel(engagement.kind)}</dd>
        </div>
        <div className="v6-el-overview__cell">
          <dt>Owner</dt>
          <dd>{formatOwner(engagement.owner)}</dd>
        </div>
        <div className="v6-el-overview__cell">
          <dt>Revision</dt>
          <dd>r{engagement.revision}</dd>
        </div>
        <div className="v6-el-overview__cell">
          <dt>Created</dt>
          <dd>{formatTick(engagement.createdTick)}</dd>
        </div>
        <div className="v6-el-overview__cell">
          <dt>Updated</dt>
          <dd>{formatTick(engagement.updatedTick)}</dd>
        </div>
      </dl>
      <p className="v6-el-overview__description">{engagement.description}</p>
      <div className="v6-el-overview__metrics">
        <div className="v6-el-overview__metric">
          <span className="v6-el-overview__metric-label">Progress</span>
          <span className="v6-el-overview__metric-value">
            {formatPercent(digest.progress)}
          </span>
        </div>
        <div className="v6-el-overview__metric">
          <span className="v6-el-overview__metric-label">Risk</span>
          <span className="v6-el-overview__metric-value">
            {digest.riskScore}
          </span>
        </div>
        <div className="v6-el-overview__metric">
          <span className="v6-el-overview__metric-label">Findings</span>
          <span className="v6-el-overview__metric-value">
            {formatCount(digest.findingCount)}
          </span>
        </div>
        <div className="v6-el-overview__metric">
          <span className="v6-el-overview__metric-label">Blockers</span>
          <span className="v6-el-overview__metric-value">
            {formatCount(digest.blockers.length)}
          </span>
        </div>
      </div>
      <p className="v6-el-overview__digest">{formatDigestLine(digest)}</p>
      {digest.blockers.length > 0 ? (
        <ul
          className="v6-el-overview__blockers"
          aria-label="Readiness blockers"
        >
          {digest.blockers.map((blocker) => (
            <li key={blocker}>{blocker}</li>
          ))}
        </ul>
      ) : null}
      <button
        className="v6-el-button v6-el-button--primary"
        type="button"
        onClick={onTransition}
      >
        Change lifecycle state
      </button>
    </div>
  );
}

function DetailEvidence({ items }: { readonly items: readonly EvidenceRef[] }) {
  if (items.length === 0) {
    return <p className="v6-el-empty-inline">No evidence attached.</p>;
  }
  return (
    <ul className="v6-el-evidence" aria-label="Evidence references">
      {items.map((item) => (
        <li
          className="v6-el-evidence__item"
          key={item.id}
          aria-label={evidenceAriaLabel(item)}
        >
          <span className="v6-el-evidence__kind">{item.kind}</span>
          <span className="v6-el-evidence__path">
            {evidenceDisplayName(item)}
          </span>
          <span className="v6-el-evidence__size">
            {formatBytes(item.sizeBytes)}
          </span>
          <span
            className={`v6-el-evidence__hash${evidenceHasHash(item) ? " v6-el-evidence__hash--ok" : ""}`}
          >
            {evidenceHasHash(item) ? "hashed" : "no hash"}
          </span>
        </li>
      ))}
    </ul>
  );
}

function DetailReports({ items }: { readonly items: readonly ReportLink[] }) {
  if (items.length === 0) {
    return <p className="v6-el-empty-inline">No reports linked.</p>;
  }
  return (
    <ul className="v6-el-reports" aria-label="Report links">
      {items.map((item) => (
        <li
          className="v6-el-reports__item"
          key={item.id}
          aria-label={reportAriaLabel(item)}
        >
          <span className="v6-el-reports__title">{item.title}</span>
          <span className="v6-el-reports__status">{item.status}</span>
          <span className="v6-el-reports__path">{item.path}</span>
          {reportIsFinal(item) ? (
            <span className="v6-el-reports__final">final</span>
          ) : null}
          <span className="v6-el-reports__line">{formatReportLine(item)}</span>
        </li>
      ))}
    </ul>
  );
}

export function DetailPane({
  engagement,
  digest,
  tab,
  scopeDraft,
  onTabChange,
  onClose,
  currentTick,
  onScopeDraftChange,
  onAddScope,
  onRemoveScope,
  onObjectiveStatus,
  onMilestoneState,
  onTransition,
}: DetailPaneProps) {
  const baseId = useId();
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const selectedIndex = Math.max(0, DETAIL_TABS.indexOf(tab));
  const handleTabKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    const next = tabKeyAction(event.key, index, DETAIL_TABS.length);
    if (next === null) return;
    event.preventDefault();
    const target = DETAIL_TABS[next];
    if (target) {
      onTabChange(target);
      tabRefs.current[next]?.focus();
    }
  };
  return (
    <aside
      className="v6-el-detail"
      aria-label={`Details for ${engagement.title}`}
    >
      <header className="v6-el-detail__header">
        <div>
          <p className="v6-el-detail__eyebrow">{kindLabel(engagement.kind)}</p>
          <h2 className="v6-el-detail__title">{engagement.title}</h2>
        </div>
        <button
          className="v6-el-button v6-el-button--ghost v6-el-button--icon"
          type="button"
          onClick={onClose}
          aria-label="Close detail pane"
        >
          ×
        </button>
      </header>
      <div
        className="v6-el-detail__tabs"
        role="tablist"
        aria-label="Engagement detail sections"
      >
        {DETAIL_TABS.map((value, index) => (
          <button
            key={value}
            ref={(element) => {
              tabRefs.current[index] = element;
            }}
            id={`${baseId}-tab-${value}`}
            className={`v6-el-detail__tab${value === tab ? " v6-el-detail__tab--active" : ""}`}
            type="button"
            role="tab"
            aria-selected={value === tab}
            aria-controls={`${baseId}-panel-${value}`}
            tabIndex={value === tab ? 0 : -1}
            onClick={() => onTabChange(value)}
            onKeyDown={(event) => handleTabKeyDown(event, index)}
          >
            {detailTabLabel(value)}
          </button>
        ))}
      </div>
      <div
        className="v6-el-detail__panel"
        id={`${baseId}-panel-${tab}`}
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-${tab}`}
        tabIndex={selectedIndex >= 0 ? 0 : -1}
      >
        {tab === "overview" ? (
          <DetailOverview
            engagement={engagement}
            digest={digest}
            onTransition={onTransition}
          />
        ) : null}
        {tab === "scope" ? (
          <ScopeEditor
            draft={scopeDraft}
            entries={engagement.scope}
            onDraftChange={onScopeDraftChange}
            onAdd={onAddScope}
            onRemove={onRemoveScope}
            onReset={() => {
              onScopeDraftChange("value", "");
              onScopeDraftChange("includes", "");
              onScopeDraftChange("excludes", "");
            }}
          />
        ) : null}
        {tab === "objectives" ? (
          <ObjectiveList
            objectives={engagement.objectives}
            currentTick={currentTick}
            onStatusChange={onObjectiveStatus}
          />
        ) : null}
        {tab === "milestones" ? (
          <MilestoneRail
            milestones={engagement.milestones}
            currentTick={currentTick}
            onStateChange={onMilestoneState}
          />
        ) : null}
        {tab === "activity" ? (
          <ActivityTimeline
            entries={engagement.activity}
            transitions={engagement.transitions}
          />
        ) : null}
        {tab === "evidence" ? (
          <DetailEvidence items={engagement.evidence} />
        ) : null}
        {tab === "report" ? <DetailReports items={engagement.reports} /> : null}
      </div>
      <footer className="v6-el-detail__footer">
        <span>{formatTick(engagement.updatedTick)}</span>
        <span>{formatDigestLine(digest)}</span>
      </footer>
    </aside>
  );
}

export function FilterBar({
  query,
  tags,
  owners,
  groupBy,
  counts,
  onSearch,
  onToggleState,
  onToggleKind,
  onTogglePriority,
  onToggleTag,
  onSort,
  onDirection,
  onGroupBy,
  onReset,
}: FilterBarProps) {
  const searchId = "v6-filter-search";
  const sortId = "v6-filter-sort";
  const groupId = "v6-filter-group";
  const active =
    query.states.length +
    query.kinds.length +
    query.priorities.length +
    query.tags.length;
  return (
    <section className="v6-el-filters" aria-label="Engagement filters">
      <div className="v6-el-filters__row">
        <label className="v6-el-field v6-el-field--search" htmlFor={searchId}>
          <span className="v6-el-field__label">Search engagements</span>
          <input
            id={searchId}
            className="v6-el-field__control"
            type="search"
            value={query.search}
            onChange={(event) => onSearch(event.target.value)}
            placeholder="Title, owner, tag…"
          />
        </label>
        <label className="v6-el-field" htmlFor={sortId}>
          <span className="v6-el-field__label">Sort</span>
          <select
            id={sortId}
            className="v6-el-field__control"
            value={query.sort}
            onChange={(event) =>
              onSort(event.target.value as EngagementQuery["sort"])
            }
          >
            {[
              "updated",
              "created",
              "title",
              "state",
              "kind",
              "owner",
              "risk",
              "progress",
            ].map((key) => (
              <option key={key} value={key}>
                {key}
              </option>
            ))}
          </select>
        </label>
        <label className="v6-el-field" htmlFor={groupId}>
          <span className="v6-el-field__label">Group</span>
          <select
            id={groupId}
            className="v6-el-field__control"
            value={groupBy}
            onChange={(event) => onGroupBy(event.target.value as GroupBy)}
          >
            {["state", "kind", "owner", "priority", "none"].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <button
          className="v6-el-button v6-el-button--ghost v6-el-button--tiny"
          type="button"
          aria-pressed={query.direction === "asc"}
          onClick={() =>
            onDirection(query.direction === "asc" ? "desc" : "asc")
          }
        >
          {query.direction === "asc" ? "Ascending" : "Descending"}
        </button>
        <button
          className="v6-el-button v6-el-button--ghost v6-el-button--tiny"
          type="button"
          onClick={onReset}
        >
          {filterSummary(active, active + 1)}
        </button>
      </div>
      <div
        className="v6-el-filters__chips"
        role="group"
        aria-label="Filter by state"
      >
        {validStates().map((state) => (
          <button
            key={state}
            type="button"
            className={`v6-el-filter-chip${query.states.includes(state) ? " v6-el-filter-chip--on" : ""}`}
            aria-pressed={query.states.includes(state)}
            onClick={() => onToggleState(state)}
          >
            {stateLabel(state)}
            <span className="v6-el-filter-chip__count">{counts[state]}</span>
          </button>
        ))}
      </div>
      <div
        className="v6-el-filters__chips"
        role="group"
        aria-label="Filter by kind"
      >
        {validKinds().map((kind) => (
          <button
            key={kind}
            type="button"
            className={`v6-el-filter-chip${query.kinds.includes(kind) ? " v6-el-filter-chip--on" : ""}`}
            aria-pressed={query.kinds.includes(kind)}
            onClick={() => onToggleKind(kind)}
          >
            {kindLabel(kind)}
          </button>
        ))}
      </div>
      <div
        className="v6-el-filters__chips"
        role="group"
        aria-label="Filter by priority"
      >
        {validPriorities().map((priority) => (
          <button
            key={priority}
            type="button"
            className={`v6-el-filter-chip${query.priorities.includes(priority) ? " v6-el-filter-chip--on" : ""}`}
            aria-pressed={query.priorities.includes(priority)}
            onClick={() => onTogglePriority(priority)}
          >
            {priorityName(priority)}
          </button>
        ))}
      </div>
      {tags.length > 0 ? (
        <div
          className="v6-el-filters__chips"
          role="group"
          aria-label="Filter by tag"
        >
          {tags.map((tag) => (
            <button
              key={tag}
              type="button"
              className={`v6-el-filter-chip${query.tags.includes(tag) ? " v6-el-filter-chip--on" : ""}`}
              aria-pressed={query.tags.includes(tag)}
              onClick={() => onToggleTag(tag)}
            >
              {filterChipLabel("tag", tag)}
            </button>
          ))}
        </div>
      ) : null}
      {owners.length > 0 ? (
        <p className="v6-el-filters__owners">
          Owners: {owners.map((owner) => formatOwner(owner)).join(", ")}
        </p>
      ) : null}
    </section>
  );
}

export function EmptyBoard({ filtered, onReset, onCreate }: EmptyBoardProps) {
  return (
    <div className="v6-el-empty" role="status">
      <div className="v6-el-empty__mark" aria-hidden="true">
        ○
      </div>
      <h3 className="v6-el-empty__title">Nothing here yet</h3>
      <p className="v6-el-empty__text">{emptyBoardMessage(filtered)}</p>
      <div className="v6-el-empty__actions">
        {filtered ? (
          <button
            className="v6-el-button v6-el-button--ghost"
            type="button"
            onClick={onReset}
          >
            Clear filters
          </button>
        ) : null}
        <button
          className="v6-el-button v6-el-button--primary"
          type="button"
          onClick={onCreate}
        >
          New engagement
        </button>
      </div>
    </div>
  );
}

export function Dialog({
  open,
  target,
  onClose,
  children,
  description,
}: DialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const panelRef = useRef<HTMLDivElement | null>(null);
  const restoreRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open) return;
    restoreRef.current = document.activeElement as HTMLElement | null;
    const panel = panelRef.current;
    if (panel) {
      const focusable = panel.querySelectorAll<HTMLElement>(
        "button, input, select, textarea, [tabindex]:not([tabindex='-1'])",
      );
      focusable[0]?.focus();
    }
    return () => {
      restoreRef.current?.focus();
    };
  }, [open]);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent<HTMLDivElement>) => {
      const action = dialogKeyAction(event.key);
      if (action === "close") {
        event.preventDefault();
        onClose();
      } else if (action === "trap") {
        const panel = panelRef.current;
        if (!panel) return;
        const focusable = Array.from(
          panel.querySelectorAll<HTMLElement>(
            "button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])",
          ),
        );
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    },
    [onClose],
  );

  if (!open) return null;
  const help = description ?? dialogHelpText(target);
  return (
    <div className="v6-el-dialog__backdrop" onMouseDown={onClose}>
      <div
        className={`v6-el-dialog v6-el-dialog--${target}`}
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={help ? descriptionId : undefined}
        onKeyDown={handleKeyDown}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <header className="v6-el-dialog__header">
          <h2 className="v6-el-dialog__title" id={titleId}>
            {dialogTitle(target)}
          </h2>
          <button
            className="v6-el-button v6-el-button--ghost v6-el-button--icon"
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
          >
            ×
          </button>
        </header>
        {help ? (
          <p className="v6-el-dialog__description" id={descriptionId}>
            {help}
          </p>
        ) : null}
        <div className="v6-el-dialog__body">{children}</div>
      </div>
    </div>
  );
}

export function StatusBar({
  text,
  notice,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
}: StatusBarProps) {
  return (
    <footer className="v6-el-status" role="status" aria-live="polite">
      <span className="v6-el-status__text">{text}</span>
      <span className="v6-el-status__notice">{notice}</span>
      <span className="v6-el-status__actions">
        <button
          className="v6-el-button v6-el-button--tiny"
          type="button"
          onClick={onUndo}
          disabled={!canUndo}
          aria-label="Undo last change"
        >
          Undo
        </button>
        <button
          className="v6-el-button v6-el-button--tiny"
          type="button"
          onClick={onRedo}
          disabled={!canRedo}
          aria-label="Redo last change"
        >
          Redo
        </button>
      </span>
    </footer>
  );
}

export function EngagementKindField({
  value,
  onChange,
}: {
  readonly value: EngagementKind;
  readonly onChange: (value: EngagementKind) => void;
}) {
  return (
    <label className="v6-el-field" htmlFor="v6-new-kind">
      <span className="v6-el-field__label">Engagement kind</span>
      <select
        id="v6-new-kind"
        className="v6-el-field__control"
        value={value}
        onChange={(event) => onChange(coerceKind(event.target.value))}
      >
        {validKinds().map((kind) => (
          <option key={kind} value={kind}>
            {kindLabel(kind)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function PriorityField({
  value,
  onChange,
}: {
  readonly value: Priority;
  readonly onChange: (value: Priority) => void;
}) {
  return (
    <label className="v6-el-field" htmlFor="v6-new-priority">
      <span className="v6-el-field__label">Default priority</span>
      <select
        id="v6-new-priority"
        className="v6-el-field__control"
        value={value}
        onChange={(event) => onChange(coercePriority(event.target.value))}
      >
        {validPriorities().map((priority) => (
          <option key={priority} value={priority}>
            {priorityLabel(priority)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function StateField({
  value,
  onChange,
}: {
  readonly value: EngagementState;
  readonly onChange: (value: EngagementState) => void;
}) {
  return (
    <label className="v6-el-field" htmlFor="v6-transition-state">
      <span className="v6-el-field__label">Target state</span>
      <select
        id="v6-transition-state"
        className="v6-el-field__control"
        value={value}
        onChange={(event) => onChange(coerceState(event.target.value))}
      >
        {validStates().map((state) => (
          <option key={state} value={state}>
            {stateLabel(state)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function useDialogKeyboard(
  open: boolean,
  target: Exclude<DialogTarget, null> | null,
  onClose: () => void,
): string {
  const [hint, setHint] = useState<string>("");
  useEffect(() => {
    if (!open || target === null) {
      setHint("");
      return;
    }
    setHint(dialogInitialFocus(target));
  }, [open, target]);
  useEffect(() => {
    if (!open) return;
    const listener = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [open, onClose]);
  return hint;
}
