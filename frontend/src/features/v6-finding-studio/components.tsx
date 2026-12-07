import { useEffect, useMemo, useState } from "react";

import {
  Confidence,
  FindingState,
  RemediationState,
  Severity,
  type CvssExplanation,
  type CvssScore,
  type DedupeGroup,
  type EvidenceLink,
  type Finding,
  type FindingDigest,
  type FindingQuery,
  type MetricDefinition,
  type QueryFacet,
  type QueryFacets,
  type RemediationStep,
  type ReproductionStep,
  type StudioStats,
  type WorkflowTransition,
} from "./types";
import {
  METRIC_DEFINITIONS,
  formatScore,
  parseVector,
  riskNarrative,
  updateScore,
} from "./cvss";
import { allTransitions } from "./state";
import {
  assetLabel,
  compactTags,
  confidenceLabel,
  confidenceTone,
  cvssBandLabel,
  dedupeScoreColor,
  dedupeScoreLabel,
  evidenceCountLabel,
  evidenceGlyph,
  evidenceLabel,
  formatCvss,
  formatRelativeTime,
  healthColor,
  healthLabel,
  remediationLabel,
  remediationProgress,
  remediationTone,
  reproductionCountLabel,
  severityDescription,
  severityGlyph,
  severityLabel,
  severityTone,
  sortFieldLabel,
  stateLabel,
  stateTone,
  titleCase,
  toneStyle,
} from "./format";

const TEMPORAL_KEYS = new Set([
  "exploitCodeMaturity",
  "remediationLevel",
  "reportConfidence",
]);

export interface SeverityBadgeModel {
  label: string;
  score: string;
  glyph: string;
  description: string;
  style: Record<string, string>;
  band: string;
}

export function severityBadgeModel(
  severity: Severity,
  score: number,
): SeverityBadgeModel {
  return {
    label: severityLabel(severity),
    score: Number.isFinite(score) ? formatScore(score) : "",
    glyph: severityGlyph(severity),
    description: severityDescription(severity),
    style: toneStyle(severityTone(severity)),
    band: Number.isFinite(score)
      ? cvssBandLabel(score)
      : severityLabel(severity),
  };
}

export interface SeverityBadgeProps {
  severity: Severity;
  score?: number;
  size?: "sm" | "md";
  showScore?: boolean;
}

export function SeverityBadge({
  severity,
  score = Number.NaN,
  size = "md",
  showScore = false,
}: SeverityBadgeProps) {
  const model = severityBadgeModel(severity, score);
  return (
    <span
      className={`v6-severity-badge v6-severity-badge--${size} v6-severity-badge--${severity}`}
      style={model.style}
      title={model.description}
      data-band={model.band}
    >
      <span className="v6-severity-badge__glyph" aria-hidden="true">
        {model.glyph}
      </span>
      <span className="v6-severity-badge__label">{model.label}</span>
      {showScore && model.score ? (
        <span className="v6-severity-badge__score">{model.score}</span>
      ) : null}
    </span>
  );
}

export interface StateChipProps {
  state: FindingState;
}

export function StateChip({ state }: StateChipProps) {
  return (
    <span
      className={`v6-state-chip v6-state-chip--${state}`}
      style={toneStyle(stateTone(state))}
    >
      {stateLabel(state)}
    </span>
  );
}

export interface ConfidenceChipProps {
  confidence: Confidence;
}

export function ConfidenceChip({ confidence }: ConfidenceChipProps) {
  return (
    <span
      className={`v6-confidence-chip v6-confidence-chip--${confidence}`}
      style={toneStyle(confidenceTone(confidence))}
    >
      {confidenceLabel(confidence)}
    </span>
  );
}

export interface FindingCardModel {
  tags: string[];
  asset: string;
  evidence: string;
  updated: string;
  score: string;
  band: string;
  style: Record<string, string>;
}

export function findingCardModel(finding: FindingDigest): FindingCardModel {
  return {
    tags: compactTags(finding.tags),
    asset: assetLabel(
      finding.assetCount > 0 ? [`${finding.assetCount} assets`] : [],
    ),
    evidence: evidenceCountLabel(finding.evidenceCount),
    updated: formatRelativeTime(finding.updatedAt),
    score: formatCvss(finding.cvssScore),
    band: cvssBandLabel(finding.cvssScore),
    style: toneStyle(severityTone(finding.severity)),
  };
}

export interface FindingCardProps {
  finding: FindingDigest;
  selected?: boolean;
  checked?: boolean;
  onSelect?: (id: string) => void;
  onToggle?: (id: string) => void;
}

export function FindingCard({
  finding,
  selected = false,
  checked = false,
  onSelect,
  onToggle,
}: FindingCardProps) {
  const model = findingCardModel(finding);
  return (
    <article
      className={`v6-finding-card${selected ? " v6-finding-card--selected" : ""}`}
      style={model.style}
      onClick={() => onSelect?.(finding.id)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          onSelect?.(finding.id);
        }
      }}
      role="button"
      tabIndex={0}
      aria-pressed={selected}
    >
      <div className="v6-finding-card__rail" aria-hidden="true" />
      <div className="v6-finding-card__body">
        <header className="v6-finding-card__header">
          <input
            className="v6-finding-card__check"
            type="checkbox"
            checked={checked}
            aria-label={`Select ${finding.key}`}
            onClick={(event) => event.stopPropagation()}
            onChange={() => onToggle?.(finding.id)}
          />
          <span className="v6-finding-card__key">{finding.key}</span>
          <SeverityBadge
            severity={finding.severity}
            score={finding.cvssScore}
          />
          <StateChip state={finding.state} />
          <span className="v6-finding-card__score" title={model.band}>
            {model.score}
          </span>
        </header>
        <h3 className="v6-finding-card__title">{finding.title}</h3>
        <div className="v6-finding-card__meta">
          <ConfidenceChip confidence={finding.confidence} />
          <span className="v6-finding-card__asset">{model.asset}</span>
          <span className="v6-finding-card__evidence">{model.evidence}</span>
          <span className="v6-finding-card__assignee">
            {finding.assignee || "Unassigned"}
          </span>
          <span className="v6-finding-card__updated">{model.updated}</span>
        </div>
        {model.tags.length ? (
          <div className="v6-finding-card__tags">
            {model.tags.map((tag) => (
              <span key={tag} className="v6-tag">
                {tag}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </article>
  );
}

export interface CvssEditorGroups {
  base: MetricDefinition[];
  temporal: MetricDefinition[];
  environmental: MetricDefinition[];
}

export function cvssEditorGroups(): CvssEditorGroups {
  const base: MetricDefinition[] = [];
  const temporal: MetricDefinition[] = [];
  const environmental: MetricDefinition[] = [];
  for (const definition of METRIC_DEFINITIONS) {
    if (!definition.optional) {
      base.push(definition);
    } else if (TEMPORAL_KEYS.has(definition.key)) {
      temporal.push(definition);
    } else {
      environmental.push(definition);
    }
  }
  return { base, temporal, environmental };
}

export interface CvssPreviewModel {
  base: string;
  temporal: string;
  environmental: string;
  band: string;
  narrative: string;
  valid: boolean;
  error: string;
}

export function cvssPreviewModel(score: CvssScore): CvssPreviewModel {
  return {
    base: formatScore(score.baseScore),
    temporal: formatScore(score.temporalScore),
    environmental: formatScore(score.environmentalScore),
    band: cvssBandLabel(score.baseScore),
    narrative: riskNarrative(score),
    valid: score.valid,
    error: score.errors.length ? score.errors[0] : "",
  };
}

export interface MetricSelectProps {
  definition: MetricDefinition;
  score: CvssScore;
  onChange: (score: CvssScore) => void;
}

function MetricSelect({ definition, score, onChange }: MetricSelectProps) {
  const current = (score.metrics as unknown as Record<string, string>)[
    definition.key
  ];
  return (
    <label className="v6-cvss-metric">
      <span className="v6-cvss-metric__label">
        {definition.label}
        <span className="v6-cvss-metric__code">{definition.code}</span>
      </span>
      <select
        className="v6-cvss-metric__select"
        value={current}
        title={definition.description}
        onChange={(event) =>
          onChange(updateScore(score, definition.key, event.target.value))
        }
      >
        {definition.options.map((option) => (
          <option key={option.code} value={option.code}>
            {option.code === "X"
              ? option.label
              : `${option.label} (${option.code})`}
          </option>
        ))}
      </select>
    </label>
  );
}

export interface CvssEditorProps {
  score: CvssScore;
  onChange: (score: CvssScore) => void;
  onPreset?: (vector: string) => void;
  presets?: Array<{ key: string; label: string; vector: string }>;
  compact?: boolean;
}

export function CvssEditor({
  score,
  onChange,
  onPreset,
  presets = [],
  compact = false,
}: CvssEditorProps) {
  const groups = useMemo(() => cvssEditorGroups(), []);
  const preview = cvssPreviewModel(score);
  const [draft, setDraft] = useState(score.vector);
  const [error, setError] = useState("");

  useEffect(() => {
    setDraft(score.vector);
    setError("");
  }, [score.vector]);

  function applyDraft(value: string) {
    setDraft(value);
    const parsed = parseVector(value);
    if (parsed.valid) {
      setError("");
      onChange(parsed);
    } else {
      setError(parsed.errors[0] ?? "Invalid vector");
    }
  }

  return (
    <section
      className={`v6-cvss-editor${compact ? " v6-cvss-editor--compact" : ""}`}
      aria-label="CVSS scoring"
    >
      <header className="v6-cvss-editor__header">
        <div className="v6-cvss-editor__preview">
          <span className="v6-cvss-editor__score">{preview.base}</span>
          <span className="v6-cvss-editor__band">{preview.band}</span>
        </div>
        <p className="v6-cvss-editor__narrative">{preview.narrative}</p>
      </header>
      <label className="v6-cvss-editor__vector">
        <span className="v6-cvss-editor__vector-label">Vector</span>
        <input
          className="v6-cvss-editor__input"
          value={draft}
          spellCheck={false}
          onChange={(event) => applyDraft(event.target.value)}
        />
      </label>
      {error ? <p className="v6-cvss-editor__error">{error}</p> : null}
      <div className="v6-cvss-editor__scores">
        <span className="v6-cvss-editor__score-pill">Base {preview.base}</span>
        <span className="v6-cvss-editor__score-pill">
          Temporal {preview.temporal}
        </span>
        <span className="v6-cvss-editor__score-pill">
          Environmental {preview.environmental}
        </span>
      </div>
      {presets.length ? (
        <div className="v6-cvss-editor__presets">
          {presets.map((preset) => (
            <button
              key={preset.key}
              type="button"
              className="v6-cvss-preset"
              onClick={() => {
                if (onPreset) {
                  onPreset(preset.vector);
                } else {
                  applyDraft(preset.vector);
                }
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>
      ) : null}
      <div className="v6-cvss-editor__metrics">
        <fieldset className="v6-cvss-group">
          <legend className="v6-cvss-group__legend">Base</legend>
          {groups.base.map((definition) => (
            <MetricSelect
              key={definition.key}
              definition={definition}
              score={score}
              onChange={onChange}
            />
          ))}
        </fieldset>
        <fieldset className="v6-cvss-group">
          <legend className="v6-cvss-group__legend">Temporal</legend>
          {groups.temporal.map((definition) => (
            <MetricSelect
              key={definition.key}
              definition={definition}
              score={score}
              onChange={onChange}
            />
          ))}
        </fieldset>
        <fieldset className="v6-cvss-group">
          <legend className="v6-cvss-group__legend">Environmental</legend>
          {groups.environmental.map((definition) => (
            <MetricSelect
              key={definition.key}
              definition={definition}
              score={score}
              onChange={onChange}
            />
          ))}
        </fieldset>
      </div>
    </section>
  );
}

export interface RemediationSummary {
  total: number;
  done: number;
  percent: number;
  label: string;
  color: string;
}

export function remediationSummary(
  steps: RemediationStep[],
): RemediationSummary {
  const progress = remediationProgress(steps);
  return {
    total: progress.total,
    done: progress.done,
    percent: progress.percent,
    label: healthLabel(progress.percent),
    color: healthColor(progress.percent),
  };
}

export interface RemediationListProps {
  steps: RemediationStep[];
  onChange?: (step: RemediationStep) => void;
  onRemove?: (id: string) => void;
  editable?: boolean;
}

export function RemediationList({
  steps,
  onChange,
  onRemove,
  editable = true,
}: RemediationListProps) {
  const summary = remediationSummary(steps);
  return (
    <section className="v6-remediation-list" aria-label="Remediation plan">
      <header className="v6-remediation-list__header">
        <span className="v6-remediation-list__title">Remediation</span>
        <span
          className="v6-remediation-list__health"
          style={{ color: summary.color }}
        >
          {summary.label}
        </span>
        <span className="v6-remediation-list__count">
          {summary.done}/{summary.total}
        </span>
      </header>
      <div className="v6-progress" aria-hidden="true">
        <div
          className="v6-progress__bar"
          style={{
            width: `${summary.percent * 100}%`,
            background: summary.color,
          }}
        />
      </div>
      {steps.length === 0 ? (
        <p className="v6-remediation-list__empty">No remediation steps yet.</p>
      ) : (
        <ol className="v6-remediation-list__items">
          {steps.map((step) => (
            <li
              key={step.id}
              className={`v6-remediation-list__item${step.done ? " v6-remediation-list__item--done" : ""}`}
            >
              <div className="v6-remediation-list__item-head">
                <input
                  type="checkbox"
                  checked={step.done}
                  disabled={!editable}
                  aria-label={`Mark ${step.title} done`}
                  onChange={(event) =>
                    onChange?.({
                      ...step,
                      done: event.target.checked,
                      state: event.target.checked
                        ? RemediationState.Resolved
                        : step.state,
                    })
                  }
                />
                <span className="v6-remediation-list__item-title">
                  {step.title}
                </span>
                <span
                  className="v6-remediation-list__state"
                  style={toneStyle(remediationTone(step.state))}
                >
                  {remediationLabel(step.state)}
                </span>
              </div>
              {step.detail ? (
                <p className="v6-remediation-list__detail">{step.detail}</p>
              ) : null}
              <div className="v6-remediation-list__item-meta">
                <span>Priority {step.priority}</span>
                <span>{step.owner || "Unassigned"}</span>
                {step.dueAt ? <span>Due {step.dueAt}</span> : null}
                {editable ? (
                  <select
                    className="v6-remediation-list__select"
                    value={step.state}
                    onChange={(event) =>
                      onChange?.({
                        ...step,
                        state: event.target.value as RemediationState,
                      })
                    }
                  >
                    {Object.values(RemediationState).map((state) => (
                      <option key={state} value={state}>
                        {remediationLabel(state)}
                      </option>
                    ))}
                  </select>
                ) : null}
                {editable && onRemove ? (
                  <button
                    type="button"
                    className="v6-remediation-list__remove"
                    onClick={() => onRemove(step.id)}
                  >
                    Remove
                  </button>
                ) : null}
              </div>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

export interface DedupeCandidateView {
  id: string;
  key: string;
  title: string;
  score: number;
  label: string;
  color: string;
  reason: string;
}

export interface DedupeGroupView {
  key: string;
  title: string;
  primaryId: string;
  count: number;
  candidates: DedupeCandidateView[];
}

export interface DedupePanelModel {
  groups: DedupeGroupView[];
  totalGroups: number;
  totalCandidates: number;
}

export function dedupePanelModel(groups: DedupeGroup[]): DedupePanelModel {
  const views = groups.map((group) => ({
    key: group.key,
    title: group.title,
    primaryId: group.primaryId,
    count: group.count,
    candidates: group.candidates.map((candidate) => ({
      id: candidate.id,
      key: candidate.key,
      title: candidate.title,
      score: candidate.score,
      label: dedupeScoreLabel(candidate.score),
      color: dedupeScoreColor(candidate.score),
      reason: candidate.reason,
    })),
  }));
  return {
    groups: views,
    totalGroups: views.length,
    totalCandidates: views.reduce(
      (total, group) => total + group.candidates.length,
      0,
    ),
  };
}

export interface DedupePanelProps {
  groups: DedupeGroup[];
  onMerge?: (primaryId: string, duplicateIds: string[]) => void;
  onSelect?: (id: string) => void;
}

export function DedupePanel({ groups, onMerge, onSelect }: DedupePanelProps) {
  const model = useMemo(() => dedupePanelModel(groups), [groups]);
  const [selected, setSelected] = useState<string[]>([]);

  function toggle(id: string) {
    setSelected((current) =>
      current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id],
    );
  }

  return (
    <section className="v6-dedupe-panel" aria-label="Duplicate detection">
      <header className="v6-dedupe-panel__header">
        <span className="v6-dedupe-panel__title">Duplicate candidates</span>
        <span className="v6-dedupe-panel__count">
          {model.totalGroups} groups / {model.totalCandidates} matches
        </span>
      </header>
      {model.groups.length === 0 ? (
        <p className="v6-dedupe-panel__empty">
          No duplicate groups detected in the current set.
        </p>
      ) : (
        <div className="v6-dedupe-panel__groups">
          {model.groups.map((group) => (
            <article key={group.key} className="v6-dedupe-panel__group">
              <header className="v6-dedupe-panel__group-head">
                <span className="v6-dedupe-panel__group-key">{group.key}</span>
                <button
                  type="button"
                  className="v6-dedupe-panel__primary"
                  onClick={() => onSelect?.(group.primaryId)}
                >
                  {group.title}
                </button>
                <span className="v6-dedupe-panel__group-count">
                  {group.count} findings
                </span>
              </header>
              <ul className="v6-dedupe-panel__candidates">
                {group.candidates.map((candidate) => (
                  <li key={candidate.id} className="v6-dedupe-panel__candidate">
                    <input
                      type="checkbox"
                      checked={selected.includes(candidate.id)}
                      aria-label={`Merge ${candidate.key}`}
                      onChange={() => toggle(candidate.id)}
                    />
                    <button
                      type="button"
                      className="v6-dedupe-panel__candidate-title"
                      onClick={() => onSelect?.(candidate.id)}
                    >
                      {candidate.key} {candidate.title}
                    </button>
                    <span
                      className="v6-dedupe-panel__score"
                      style={{ color: candidate.color }}
                    >
                      {candidate.label} {Math.round(candidate.score * 100)}%
                    </span>
                    <span className="v6-dedupe-panel__reason">
                      {candidate.reason}
                    </span>
                  </li>
                ))}
              </ul>
              <footer className="v6-dedupe-panel__group-foot">
                <span>{group.count - 1} possible duplicates</span>
                <button
                  type="button"
                  className="v6-btn v6-btn--primary"
                  disabled={selected.length === 0}
                  onClick={() => {
                    onMerge?.(group.primaryId, selected);
                    setSelected([]);
                  }}
                >
                  Merge selected into primary
                </button>
              </footer>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

export interface WorkflowButton {
  transition: WorkflowTransition;
  label: string;
  enabled: boolean;
  danger: boolean;
  blockers: string[];
  target: FindingState;
}

export function workflowButtons(finding: Finding): WorkflowButton[] {
  return allTransitions(finding).map(({ transition, blockers, enabled }) => ({
    transition,
    label: transition.label,
    enabled,
    danger: transition.danger,
    blockers,
    target: transition.to,
  }));
}

export interface WorkflowBarProps {
  finding: Finding;
  onTransition?: (to: FindingState) => void;
  onUndo?: () => void;
  onRedo?: () => void;
  canUndo?: boolean;
  canRedo?: boolean;
}

export function WorkflowBar({
  finding,
  onTransition,
  onUndo,
  onRedo,
  canUndo = false,
  canRedo = false,
}: WorkflowBarProps) {
  const buttons = workflowButtons(finding);
  return (
    <div
      className="v6-workflow-bar"
      role="toolbar"
      aria-label="Workflow actions"
    >
      <div className="v6-workflow-bar__current">
        <span className="v6-workflow-bar__label">Workflow</span>
        <StateChip state={finding.state} />
      </div>
      <div className="v6-workflow-bar__buttons">
        {buttons.map((button) => (
          <button
            key={`${button.transition.from}-${button.target}`}
            type="button"
            className={`v6-btn v6-btn--sm${button.danger ? " v6-btn--danger" : ""}`}
            disabled={!button.enabled}
            title={
              button.enabled
                ? button.label
                : button.blockers.join(", ") || "Blocked"
            }
            onClick={() => onTransition?.(button.target)}
          >
            {button.label}
          </button>
        ))}
        {buttons.length === 0 ? (
          <span className="v6-workflow-bar__terminal">
            No actions available
          </span>
        ) : null}
      </div>
      <div className="v6-workflow-bar__history">
        <button
          type="button"
          className="v6-btn v6-btn--ghost v6-btn--sm"
          disabled={!canUndo}
          onClick={onUndo}
        >
          Undo
        </button>
        <button
          type="button"
          className="v6-btn v6-btn--ghost v6-btn--sm"
          disabled={!canRedo}
          onClick={onRedo}
        >
          Redo
        </button>
      </div>
    </div>
  );
}

export interface DetailSection {
  key: string;
  title: string;
  count: number;
}

export function detailSections(finding: Finding): DetailSection[] {
  return [
    { key: "cvss", title: "CVSS", count: 1 },
    {
      key: "reproduction",
      title: "Reproduction",
      count: finding.reproduction.length,
    },
    { key: "evidence", title: "Evidence", count: finding.evidence.length },
    {
      key: "remediation",
      title: "Remediation",
      count: finding.remediation.length,
    },
    {
      key: "references",
      title: "References",
      count: finding.references.length,
    },
    { key: "dedupe", title: "Duplicates", count: finding.dedupeKey ? 1 : 0 },
  ];
}

export interface DetailPaneProps {
  finding: Finding;
  explanation?: CvssExplanation;
  onCvssChange?: (score: CvssScore) => void;
  onTransition?: (to: FindingState) => void;
  onRemediationChange?: (step: RemediationStep) => void;
  onReproductionToggle?: (step: ReproductionStep) => void;
  onEvidenceSelect?: (evidence: EvidenceLink) => void;
  onUndo?: () => void;
  onRedo?: () => void;
  canUndo?: boolean;
  canRedo?: boolean;
}

export function DetailPane({
  finding,
  explanation,
  onCvssChange,
  onTransition,
  onRemediationChange,
  onReproductionToggle,
  onEvidenceSelect,
  onUndo,
  onRedo,
  canUndo,
  canRedo,
}: DetailPaneProps) {
  const sections = detailSections(finding);
  const repro = [...finding.reproduction].sort(
    (first, second) => first.order - second.order,
  );
  return (
    <article className="v6-detail-pane" aria-label="Finding detail">
      <header className="v6-detail-pane__header">
        <div className="v6-detail-pane__identity">
          <span className="v6-detail-pane__key">{finding.key}</span>
          <SeverityBadge
            severity={finding.severity}
            score={finding.cvss.baseScore}
            showScore
          />
          <StateChip state={finding.state} />
          <ConfidenceChip confidence={finding.confidence} />
        </div>
        <h2 className="v6-detail-pane__title">{finding.title}</h2>
        <p className="v6-detail-pane__summary">
          {finding.summary || finding.description || "No summary provided."}
        </p>
        <div className="v6-detail-pane__meta">
          <span>{finding.assignee || "Unassigned"}</span>
          <span>Updated {formatRelativeTime(finding.updatedAt)}</span>
          <span>Revision {finding.revision}</span>
          <span>{assetLabel(finding.assets)}</span>
        </div>
      </header>

      <WorkflowBar
        finding={finding}
        onTransition={onTransition}
        onUndo={onUndo}
        onRedo={onRedo}
        canUndo={canUndo}
        canRedo={canRedo}
      />

      <nav className="v6-detail-pane__sections" aria-label="Finding sections">
        {sections.map((section) => (
          <a
            key={section.key}
            className="v6-detail-pane__section-link"
            href={`#v6-${section.key}`}
          >
            {section.title}
            <span className="v6-detail-pane__section-count">
              {section.count}
            </span>
          </a>
        ))}
      </nav>

      <section id="v6-cvss" className="v6-detail-pane__section">
        <h3 className="v6-detail-pane__section-title">CVSS</h3>
        {onCvssChange ? (
          <CvssEditor score={finding.cvss} onChange={onCvssChange} compact />
        ) : (
          <div className="v6-detail-pane__cvss-summary">
            <span className="v6-detail-pane__cvss-score">
              {finding.cvss.baseScore.toFixed(1)}
            </span>
            <span className="v6-detail-pane__cvss-vector">
              {finding.cvss.vector}
            </span>
            {explanation ? (
              <ul className="v6-detail-pane__cvss-notes">
                {explanation.notes.map((note) => (
                  <li key={note}>{note}</li>
                ))}
              </ul>
            ) : null}
          </div>
        )}
      </section>

      <section id="v6-reproduction" className="v6-detail-pane__section">
        <h3 className="v6-detail-pane__section-title">
          Reproduction
          <span className="v6-detail-pane__section-meta">
            {reproductionCountLabel(repro.length)}
          </span>
        </h3>
        {repro.length === 0 ? (
          <p className="v6-detail-pane__empty">
            No reproduction steps recorded.
          </p>
        ) : (
          <ol className="v6-repro-list">
            {repro.map((step) => (
              <li
                key={step.id}
                className={`v6-repro-step${step.complete ? " v6-repro-step--done" : ""}`}
              >
                <div className="v6-repro-step__head">
                  <span className="v6-repro-step__order">{step.order}</span>
                  <label className="v6-repro-step__label">
                    <input
                      type="checkbox"
                      checked={step.complete}
                      onChange={() => onReproductionToggle?.(step)}
                    />
                    <span>{step.action}</span>
                  </label>
                </div>
                <div className="v6-repro-step__grid">
                  <span className="v6-repro-step__field">
                    <em>Expected</em>
                    {step.expected || "Not documented"}
                  </span>
                  <span className="v6-repro-step__field">
                    <em>Observed</em>
                    {step.observed || "Not documented"}
                  </span>
                  {step.tool ? (
                    <span className="v6-repro-step__field">
                      <em>Tool</em>
                      {step.tool}
                    </span>
                  ) : null}
                </div>
                {step.request ? (
                  <pre className="v6-repro-step__code">{step.request}</pre>
                ) : null}
                {step.response ? (
                  <pre className="v6-repro-step__code">{step.response}</pre>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </section>

      <section id="v6-evidence" className="v6-detail-pane__section">
        <h3 className="v6-detail-pane__section-title">
          Evidence
          <span className="v6-detail-pane__section-meta">
            {evidenceCountLabel(finding.evidence.length)}
          </span>
        </h3>
        {finding.evidence.length === 0 ? (
          <p className="v6-detail-pane__empty">No evidence attached.</p>
        ) : (
          <ul className="v6-evidence-list">
            {finding.evidence.map((item) => (
              <li key={item.id} className="v6-evidence-item">
                <button
                  type="button"
                  className="v6-evidence-item__button"
                  onClick={() => onEvidenceSelect?.(item)}
                >
                  <span className="v6-evidence-item__glyph">
                    {evidenceGlyph(item.kind)}
                  </span>
                  <span className="v6-evidence-item__label">{item.label}</span>
                  <span className="v6-evidence-item__kind">
                    {evidenceLabel(item.kind)}
                  </span>
                  {item.redacted ? (
                    <span className="v6-evidence-item__redacted">Redacted</span>
                  ) : null}
                </button>
                {item.caption ? (
                  <p className="v6-evidence-item__caption">{item.caption}</p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section id="v6-remediation" className="v6-detail-pane__section">
        <RemediationList
          steps={finding.remediation}
          onChange={onRemediationChange}
          editable={Boolean(onRemediationChange)}
        />
      </section>

      <section id="v6-references" className="v6-detail-pane__section">
        <h3 className="v6-detail-pane__section-title">References</h3>
        {finding.references.length === 0 ? (
          <p className="v6-detail-pane__empty">No references recorded.</p>
        ) : (
          <ul className="v6-reference-list">
            {finding.references.map((reference) => (
              <li key={reference.id} className="v6-reference-item">
                <span className="v6-reference-item__kind">
                  {titleCase(reference.kind)}
                </span>
                <span className="v6-reference-item__label">
                  {reference.label}
                </span>
                <span className="v6-reference-item__url">{reference.url}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section id="v6-dedupe" className="v6-detail-pane__section">
        <h3 className="v6-detail-pane__section-title">Dedupe</h3>
        <dl className="v6-detail-pane__kv">
          <div>
            <dt>Dedupe key</dt>
            <dd>{finding.dedupeKey || "Not set"}</dd>
          </div>
          <div>
            <dt>Group</dt>
            <dd>{finding.dedupeGroup || "Ungrouped"}</dd>
          </div>
        </dl>
      </section>
    </article>
  );
}

export interface FilterChip {
  key: string;
  label: string;
  field: "state" | "severity" | "confidence" | "tag" | "assignee" | "text";
  value: string;
}

export function activeFilterCount(query: FindingQuery): number {
  return (
    (query.text.trim() ? 1 : 0) +
    query.states.length +
    query.severities.length +
    query.confidences.length +
    query.tags.length +
    (query.assignee.trim() ? 1 : 0) +
    (query.dedupeKey.trim() ? 1 : 0) +
    (query.includeArchived ? 1 : 0)
  );
}

export function filterChips(query: FindingQuery): FilterChip[] {
  const chips: FilterChip[] = [];
  if (query.text.trim()) {
    chips.push({
      key: "text",
      label: `"${query.text.trim()}"`,
      field: "text",
      value: query.text,
    });
  }
  for (const state of query.states) {
    chips.push({
      key: `state-${state}`,
      label: stateLabel(state),
      field: "state",
      value: state,
    });
  }
  for (const severity of query.severities) {
    chips.push({
      key: `severity-${severity}`,
      label: severityLabel(severity),
      field: "severity",
      value: severity,
    });
  }
  for (const confidence of query.confidences) {
    chips.push({
      key: `confidence-${confidence}`,
      label: confidenceLabel(confidence),
      field: "confidence",
      value: confidence,
    });
  }
  for (const tag of query.tags) {
    chips.push({
      key: `tag-${tag}`,
      label: `#${tag}`,
      field: "tag",
      value: tag,
    });
  }
  if (query.assignee.trim()) {
    chips.push({
      key: "assignee",
      label: `@${query.assignee.trim()}`,
      field: "assignee",
      value: query.assignee,
    });
  }
  return chips;
}

function facetButton(
  facet: QueryFacet,
  onClick: (value: string) => void,
): JSX.Element {
  return (
    <button
      key={facet.key}
      type="button"
      className={`v6-filter-chip${facet.active ? " v6-filter-chip--active" : ""}`}
      onClick={() => onClick(facet.value)}
      aria-pressed={facet.active}
    >
      <span className="v6-filter-chip__label">{facet.label}</span>
      <span className="v6-filter-chip__count">{facet.count}</span>
    </button>
  );
}

export interface FilterBarProps {
  query: FindingQuery;
  facets: QueryFacets;
  stats?: StudioStats;
  onQuery: (patch: Partial<FindingQuery>) => void;
  onReset?: () => void;
}

export function FilterBar({
  query,
  facets,
  stats,
  onQuery,
  onReset,
}: FilterBarProps) {
  const active = activeFilterCount(query);
  const chips = filterChips(query);
  return (
    <section className="v6-filter-bar" aria-label="Finding filters">
      <div className="v6-filter-bar__search">
        <input
          className="v6-filter-bar__input"
          type="search"
          value={query.text}
          placeholder="Search findings, assets, CWE, CVE"
          onChange={(event) => onQuery({ text: event.target.value, page: 1 })}
        />
      </div>
      <div className="v6-filter-bar__row">
        <div className="v6-filter-bar__group">
          <span className="v6-filter-bar__group-label">Severity</span>
          {facets.severities.map((facet) =>
            facetButton(facet, (value) =>
              onQuery({
                severities: query.severities.includes(value as Severity)
                  ? query.severities.filter((item) => item !== value)
                  : [...query.severities, value as Severity],
                page: 1,
              }),
            ),
          )}
        </div>
        <div className="v6-filter-bar__group">
          <span className="v6-filter-bar__group-label">State</span>
          {facets.states.map((facet) =>
            facetButton(facet, (value) =>
              onQuery({
                states: query.states.includes(value as FindingState)
                  ? query.states.filter((item) => item !== value)
                  : [...query.states, value as FindingState],
                page: 1,
              }),
            ),
          )}
        </div>
      </div>
      <div className="v6-filter-bar__row">
        <div className="v6-filter-bar__group">
          <span className="v6-filter-bar__group-label">Confidence</span>
          {facets.confidences.map((facet) =>
            facetButton(facet, (value) =>
              onQuery({
                confidences: query.confidences.includes(value as Confidence)
                  ? query.confidences.filter((item) => item !== value)
                  : [...query.confidences, value as Confidence],
                page: 1,
              }),
            ),
          )}
        </div>
        <div className="v6-filter-bar__group v6-filter-bar__group--wrap">
          <span className="v6-filter-bar__group-label">Tags</span>
          {facets.tags.slice(0, 12).map((facet) =>
            facetButton(facet, (value) =>
              onQuery({
                tags: query.tags.includes(value)
                  ? query.tags.filter((item) => item !== value)
                  : [...query.tags, value],
                page: 1,
              }),
            ),
          )}
        </div>
      </div>
      <div className="v6-filter-bar__controls">
        <label className="v6-filter-bar__control">
          <span>Sort</span>
          <select
            value={query.sort}
            onChange={(event) =>
              onQuery({
                sort: event.target.value as FindingQuery["sort"],
                page: 1,
              })
            }
          >
            {(
              [
                "updated",
                "created",
                "severity",
                "cvss",
                "state",
                "confidence",
                "title",
              ] as const
            ).map((value) => (
              <option key={value} value={value}>
                {sortFieldLabel(value)}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="v6-btn v6-btn--ghost v6-btn--sm"
          onClick={() =>
            onQuery({ direction: query.direction === "asc" ? "desc" : "asc" })
          }
        >
          {query.direction === "asc" ? "Ascending" : "Descending"}
        </button>
        <label className="v6-filter-bar__control">
          <span>Page size</span>
          <select
            value={query.perPage}
            onChange={(event) =>
              onQuery({ perPage: Number(event.target.value), page: 1 })
            }
          >
            {[10, 25, 50, 100].map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
        <label className="v6-filter-bar__control v6-filter-bar__control--toggle">
          <input
            type="checkbox"
            checked={query.includeArchived}
            onChange={(event) =>
              onQuery({ includeArchived: event.target.checked, page: 1 })
            }
          />
          <span>Include archived</span>
        </label>
        {stats ? (
          <span className="v6-filter-bar__stats">
            {stats.total} findings / {stats.validated} validated
          </span>
        ) : null}
        {onReset ? (
          <button
            type="button"
            className="v6-btn v6-btn--ghost v6-btn--sm"
            disabled={active === 0}
            onClick={onReset}
          >
            Clear filters
          </button>
        ) : null}
      </div>
      {chips.length ? (
        <div className="v6-filter-bar__chips">
          {chips.map((chip) => (
            <span key={chip.key} className="v6-filter-bar__chip">
              {chip.label}
            </span>
          ))}
        </div>
      ) : null}
    </section>
  );
}

export interface EmptyListProps {
  variant?: "no-findings" | "no-results" | "error" | "loading";
  message?: string;
  actionLabel?: string;
  onAction?: () => void;
}

export function emptyListCopy(variant: EmptyListProps["variant"]): string {
  switch (variant) {
    case "no-results":
      return "No findings match the current filters. Broaden the query or clear filters.";
    case "error":
      return "The finding list could not be loaded. Check the local service and try again.";
    case "loading":
      return "Loading findings from the local service.";
    case "no-findings":
    default:
      return "No findings yet. Capture the first observation to start the workflow.";
  }
}

export function EmptyList({
  variant = "no-findings",
  message,
  actionLabel,
  onAction,
}: EmptyListProps) {
  return (
    <div className={`v6-empty-list v6-empty-list--${variant}`}>
      <span className="v6-empty-list__icon" aria-hidden="true">
        {variant === "error" ? "!" : variant === "loading" ? "..." : "\u25cb"}
      </span>
      <h3 className="v6-empty-list__title">
        {titleCase(variant.replace("-", " "))}
      </h3>
      <p className="v6-empty-list__text">{message ?? emptyListCopy(variant)}</p>
      {actionLabel && onAction ? (
        <button
          type="button"
          className="v6-btn v6-btn--primary"
          onClick={onAction}
        >
          {actionLabel}
        </button>
      ) : null}
    </div>
  );
}

export interface SurfaceHeaderModel {
  title: string;
  subtitle: string;
  total: string;
  critical: string;
  activeFilters: string;
}

export function surfaceHeaderModel(
  stats: StudioStats,
  query: FindingQuery,
): SurfaceHeaderModel {
  return {
    title: "Finding Studio",
    subtitle: "Triage, score, dedupe, and report findings in one workspace.",
    total: String(stats.total),
    critical: String(stats.critical),
    activeFilters: String(activeFilterCount(query)),
  };
}

export interface ToolbarProps {
  stats: StudioStats;
  view: string;
  onView: (view: "list" | "detail" | "cvss" | "dedupe") => void;
  onNew?: () => void;
  onExport?: () => void;
}

export function StudioToolbar({
  stats,
  view,
  onView,
  onNew,
  onExport,
}: ToolbarProps) {
  const views: Array<{
    key: "list" | "detail" | "cvss" | "dedupe";
    label: string;
  }> = [
    { key: "list", label: "List" },
    { key: "detail", label: "Detail" },
    { key: "cvss", label: "CVSS" },
    { key: "dedupe", label: "Dedupe" },
  ];
  return (
    <div className="v6-studio-toolbar">
      <div
        className="v6-studio-toolbar__tabs"
        role="tablist"
        aria-label="Studio views"
      >
        {views.map((item) => (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={view === item.key}
            className={`v6-studio-toolbar__tab${view === item.key ? " v6-studio-toolbar__tab--active" : ""}`}
            onClick={() => onView(item.key)}
          >
            {item.label}
          </button>
        ))}
      </div>
      <div className="v6-studio-toolbar__stats">
        <span>{stats.total} total</span>
        <span>{stats.critical} critical</span>
        <span>{stats.openRemediation} open fixes</span>
      </div>
      <div className="v6-studio-toolbar__actions">
        {onNew ? (
          <button
            type="button"
            className="v6-btn v6-btn--primary v6-btn--sm"
            onClick={onNew}
          >
            New finding
          </button>
        ) : null}
        {onExport ? (
          <button
            type="button"
            className="v6-btn v6-btn--sm"
            onClick={onExport}
          >
            Export
          </button>
        ) : null}
      </div>
    </div>
  );
}
