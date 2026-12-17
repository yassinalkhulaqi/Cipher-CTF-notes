import { useState, type ReactNode } from "react";

import {
  Badge,
  Button,
  Chip,
  Divider,
  IconButton,
  KeyCap,
  Panel,
  Progress,
  StatusDot,
  Toggle,
  cx,
  progressToneFor,
  toneLabel,
  type Tone,
} from "./primitives";
import {
  Capability,
  Density,
  Locale,
  MotionPolicy,
  Severity,
  ThemeName,
  formatEntityId,
  localeLabel,
  severityRank,
  truncateText,
  type Capability as CapabilityType,
  type Density as DensityType,
  type EntityKind as EntityKindType,
  type EventRecord,
  type Locale as LocaleType,
  type MotionPolicy as MotionPolicyType,
  type Preference,
  type Severity as SeverityType,
  type ThemeName as ThemeNameType,
  type ValidationIssue,
} from "./types";
import { formatEventLine } from "./events";

export interface HealthStatus {
  status: "ok" | "degraded";
  version: string;
  uptime: number;
  checks: Record<string, boolean>;
}

export interface HealthCardProps {
  health: HealthStatus;
  onRefresh?: () => void;
  compact?: boolean;
  title?: string;
}

export interface EventFeedProps {
  events: readonly EventRecord[];
  onSelect?: (event: EventRecord) => void;
  limit?: number;
  title?: string;
  emptyLabel?: string;
}

export interface EntityCardProps {
  entity: {
    id: string;
    kind: EntityKindType;
    title: string;
    updated?: string;
    tags?: readonly string[];
  };
  selected?: boolean;
  onSelect?: () => void;
  onOpen?: () => void;
  maxTags?: number;
}

export interface CommandHintProps {
  id: string;
  title: string;
  description?: string;
  binding?: string;
  tone?: Tone;
  disabled?: boolean;
  onRun?: () => void;
}

export interface PreferencePanelProps {
  preferences: Preference;
  onChange: (patch: Partial<Preference>) => void;
  onReset?: () => void;
  title?: string;
}

export interface ValidationListProps {
  issues: readonly ValidationIssue[];
  title?: string;
  onIssueClick?: (issue: ValidationIssue) => void;
  emptyLabel?: string;
}

export interface MetricTileProps {
  label: string;
  value: number | string;
  unit?: string;
  delta?: number;
  target?: number;
  tone?: Tone;
  description?: string;
}

export interface QuickAction {
  id: string;
  label: string;
  description?: string;
  icon?: ReactNode;
  requires?: readonly CapabilityType[];
  disabled?: boolean;
  tone?: Tone;
}

export interface QuickActionsProps {
  actions: readonly QuickAction[];
  granted?: readonly CapabilityType[];
  onRun: (id: string) => void;
  title?: string;
  columns?: 2 | 3 | 4;
}

export interface EventFeedRow {
  key: string;
  label: string;
  severity: SeverityType;
  topic: string;
  sequence: number;
}

export interface ValidationGroup {
  code: string;
  issues: ValidationIssue[];
  tone: Tone;
}

export function healthTone(health: HealthStatus): Tone {
  if (health.status === "degraded") return "warning";
  const values = Object.values(health.checks);
  if (values.length === 0 || values.every((value) => value)) return "success";
  return "danger";
}

export function healthSummary(health: HealthStatus): string {
  const total = Object.keys(health.checks).length;
  const passing = Object.values(health.checks).filter(Boolean).length;
  return `${health.status} · ${passing}/${total} checks · v${health.version}`;
}

export function formatUptime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "0s";
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${Math.floor(seconds % 60)}s`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ${minutes % 60}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}

export function healthCheckRows(
  checks: Record<string, boolean>,
): { name: string; ok: boolean }[] {
  return Object.entries(checks)
    .map(([name, ok]) => ({ name, ok }))
    .sort((left, right) => left.name.localeCompare(right.name));
}

export function severityFilterOptions(): {
  value: string;
  label: string;
}[] {
  return [
    { value: "all", label: "All severities" },
    ...Object.values(Severity).map((severity) => ({
      value: severity,
      label: severity[0].toUpperCase() + severity.slice(1),
    })),
  ];
}

export function eventRowLabel(event: EventRecord): string {
  return `${formatEventLine(event)} — ${Object.keys(event.fields).length} fields`;
}

export function eventFeedModel(
  events: readonly EventRecord[],
  severityFilter: string,
  limit: number,
): EventFeedRow[] {
  const filtered =
    severityFilter === "all"
      ? [...events]
      : events.filter((event) => event.severity === severityFilter);
  return filtered
    .sort((left, right) => right.sequence - left.sequence)
    .slice(0, Math.max(0, limit))
    .map((event) => ({
      key: String(event.sequence),
      label: eventRowLabel(event),
      severity: event.severity,
      topic: event.topic,
      sequence: event.sequence,
    }));
}

export function severityTone(severity: SeverityType): Tone {
  const map: Record<SeverityType, Tone> = {
    [Severity.INFO]: "info",
    [Severity.SUCCESS]: "success",
    [Severity.WARNING]: "warning",
    [Severity.ERROR]: "danger",
  };
  return map[severity];
}

export function severityChipLabel(severity: SeverityType): string {
  return `${severity} (${severityRank(severity)})`;
}

export function entityKindTone(kind: EntityKindType): Tone {
  const map: Record<EntityKindType, Tone> = {
    note: "info",
    finding: "danger",
    evidence: "accent",
    engagement: "success",
    report: "warning",
    playbook: "accent",
    user: "neutral",
    tag: "neutral",
    artifact: "info",
  };
  return map[kind];
}

export function entityInitials(title: string): string {
  return title
    .split(/\s+/)
    .filter((part) => part.length > 0)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("");
}

export function entitySubtitle(entity: {
  kind: EntityKindType;
  updated?: string;
}): string {
  return entity.updated
    ? `${entity.kind} · updated ${entity.updated.slice(0, 10)}`
    : entity.kind;
}

export function commandHintLabel(id: string, binding?: string): string {
  return binding ? `${id} (${binding})` : id;
}

export function bindingSegments(binding: string): string[] {
  return binding.split("+").filter((part) => part.length > 0);
}

export function preferenceOptions(): {
  themes: { value: ThemeNameType; label: string }[];
  densities: { value: DensityType; label: string }[];
  motions: { value: MotionPolicyType; label: string }[];
  locales: { value: LocaleType; label: string }[];
} {
  return {
    themes: [
      { value: ThemeName.LIGHT, label: "Light" },
      { value: ThemeName.DARK, label: "Dark" },
      { value: ThemeName.SLATE, label: "Slate" },
      { value: ThemeName.CONTRAST, label: "Contrast" },
    ],
    densities: [
      { value: Density.COMPACT, label: "Compact" },
      { value: Density.COMFORTABLE, label: "Comfortable" },
      { value: Density.SPACIOUS, label: "Spacious" },
    ],
    motions: [
      { value: MotionPolicy.REDUCED, label: "Reduced" },
      { value: MotionPolicy.NORMAL, label: "Normal" },
      { value: MotionPolicy.FULL, label: "Full" },
    ],
    locales: [
      { value: Locale.EN, label: localeLabel(Locale.EN) },
      { value: Locale.FR, label: localeLabel(Locale.FR) },
      { value: Locale.DE, label: localeLabel(Locale.DE) },
      { value: Locale.ES, label: localeLabel(Locale.ES) },
      { value: Locale.AR, label: localeLabel(Locale.AR) },
    ],
  };
}

export function validationTone(code: string): Tone {
  if (code.includes("error") || code.includes("failed")) return "danger";
  if (code.includes("warn") || code.includes("invalid")) return "warning";
  if (code.includes("success") || code.includes("ok")) return "success";
  return "info";
}

export function groupValidationIssues(
  issues: readonly ValidationIssue[],
): ValidationGroup[] {
  const groups = new Map<string, ValidationIssue[]>();
  for (const issue of issues) {
    const bucket = groups.get(issue.code) ?? [];
    bucket.push(issue);
    groups.set(issue.code, bucket);
  }
  return [...groups.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([code, group]) => ({
      code,
      issues: group,
      tone: validationTone(code),
    }));
}

export function validationSummary(issues: readonly ValidationIssue[]): string {
  const groups = groupValidationIssues(issues);
  return `${issues.length} issues across ${groups.length} codes`;
}

export function validationPathLabel(issue: ValidationIssue): string {
  return issue.path || "root";
}

export function metricPercent(value: number, target?: number): number {
  if (target === undefined || target <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((value / target) * 100)));
}

export function metricTrend(delta: number): { label: string; tone: Tone } {
  if (delta > 0) return { label: `▲ ${delta}`, tone: "success" };
  if (delta < 0) return { label: `▼ ${Math.abs(delta)}`, tone: "danger" };
  return { label: "— 0", tone: "neutral" };
}

export function formatMetricValue(
  value: number | string,
  unit?: string,
): string {
  const text = typeof value === "number" ? String(value) : value;
  return unit ? `${text} ${unit}` : text;
}

export function quickActionEnabled(
  action: QuickAction,
  granted: readonly CapabilityType[],
): boolean {
  if (action.disabled) return false;
  const available = new Set(granted);
  return (action.requires ?? []).every((capability) =>
    available.has(capability),
  );
}

export function quickActionLabel(action: QuickAction): string {
  return action.description
    ? `${action.label}: ${action.description}`
    : action.label;
}

export function widgetClass(name: string, modifier?: string): string {
  return modifier
    ? `v6-widget-${name} v6-widget-${name}--${modifier}`
    : `v6-widget-${name}`;
}

export function HealthCard({
  health,
  onRefresh,
  compact = false,
  title = "Foundation health",
}: HealthCardProps) {
  const [expanded, setExpanded] = useState(false);
  const tone = healthTone(health);
  const checks = healthCheckRows(health.checks);
  return (
    <Panel
      title={title}
      description={healthSummary(health)}
      className={widgetClass("health", compact ? "compact" : undefined)}
      actions={
        <>
          <IconButton
            label={expanded ? "Hide health checks" : "Show health checks"}
            icon={expanded ? "▴" : "▾"}
            size="sm"
            pressed={expanded}
            onClick={() => setExpanded(!expanded)}
          />
          {onRefresh !== undefined && (
            <Button size="sm" variant="ghost" onClick={onRefresh}>
              Refresh
            </Button>
          )}
        </>
      }
    >
      <div className="v6-widget-health__summary">
        <StatusDot
          tone={tone}
          label={health.status}
          pulse={health.status === "degraded"}
        />
        <span className="v6-widget-health__uptime">
          Uptime {formatUptime(health.uptime)}
        </span>
        <Badge tone={tone}>{toneLabel(tone)}</Badge>
      </div>
      <Progress
        value={checks.filter((check) => check.ok).length}
        max={Math.max(1, checks.length)}
        label="Checks passing"
        tone={tone}
      />
      {expanded && (
        <ul className="v6-widget-health__checks">
          {checks.map((check) => (
            <li key={check.name} className="v6-widget-health__check">
              <StatusDot
                tone={check.ok ? "success" : "danger"}
                label={check.name}
              />
              <span>{check.name}</span>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function EventFeed({
  events,
  onSelect,
  limit = 12,
  title = "Event feed",
  emptyLabel = "No events yet",
}: EventFeedProps) {
  const [severity, setSeverity] = useState("all");
  const [topic, setTopic] = useState("all");
  const topics = [...new Set(events.map((event) => event.topic))].sort();
  const filtered = eventFeedModel(events, severity, limit).filter(
    (row) => topic === "all" || row.topic === topic,
  );
  return (
    <Panel
      title={title}
      description={`${events.length} total events`}
      className={widgetClass("events")}
      actions={
        <select
          className="v6-widget-events__filter"
          aria-label="Filter events by severity"
          value={severity}
          onChange={(event) => setSeverity(event.target.value)}
        >
          {severityFilterOptions().map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      }
    >
      <div
        className="v6-widget-events__chips"
        role="group"
        aria-label="Event topics"
      >
        <Chip
          tone={topic === "all" ? "accent" : "neutral"}
          selected={topic === "all"}
          onClick={() => setTopic("all")}
        >
          All
        </Chip>
        {topics.map((name) => (
          <Chip
            key={name}
            tone={topic === name ? "accent" : "neutral"}
            selected={topic === name}
            onClick={() => setTopic(name)}
          >
            {name}
          </Chip>
        ))}
      </div>
      {filtered.length === 0 ? (
        <p className="v6-widget-events__empty">{emptyLabel}</p>
      ) : (
        <ul className="v6-widget-events__list">
          {filtered.map((row) => (
            <li key={row.key} className="v6-widget-events__item">
              <button
                type="button"
                className="v6-widget-events__row"
                onClick={() => {
                  const event = events.find(
                    (candidate) => candidate.sequence === row.sequence,
                  );
                  if (event !== undefined) onSelect?.(event);
                }}
              >
                <Badge tone={severityTone(row.severity)}>{row.severity}</Badge>
                <span className="v6-widget-events__label">{row.label}</span>
                <span className="v6-widget-events__sequence">
                  #{row.sequence}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function EntityCard({
  entity,
  selected = false,
  onSelect,
  onOpen,
  maxTags = 3,
}: EntityCardProps) {
  const tags = entity.tags ?? [];
  return (
    <article
      className={cx(
        widgetClass("entity"),
        selected && "v6-widget-entity--selected",
      )}
      aria-selected={selected || undefined}
    >
      <header className="v6-widget-entity__header">
        <span className="v6-widget-entity__avatar" aria-hidden="true">
          {entityInitials(entity.title)}
        </span>
        <div className="v6-widget-entity__heading">
          <h3 className="v6-widget-entity__title">
            {truncateText(entity.title, 64)}
          </h3>
          <p className="v6-widget-entity__subtitle">{entitySubtitle(entity)}</p>
        </div>
        <Badge tone={entityKindTone(entity.kind)}>{entity.kind}</Badge>
      </header>
      <p className="v6-widget-entity__id">
        {formatEntityId({
          value: entity.id.split(":").slice(1).join(":") || entity.id,
          kind: entity.kind,
        })}
      </p>
      {tags.length > 0 && (
        <div className="v6-widget-entity__tags" role="group" aria-label="Tags">
          {tags.slice(0, maxTags).map((tag) => (
            <Chip key={tag} tone="neutral" size="sm">
              {tag}
            </Chip>
          ))}
          {tags.length > maxTags && (
            <span className="v6-widget-entity__more">
              +{tags.length - maxTags}
            </span>
          )}
        </div>
      )}
      <footer className="v6-widget-entity__actions">
        {onSelect !== undefined && (
          <Button
            size="sm"
            variant="ghost"
            pressed={selected}
            onClick={onSelect}
          >
            {selected ? "Selected" : "Select"}
          </Button>
        )}
        {onOpen !== undefined && (
          <Button size="sm" variant="secondary" onClick={onOpen}>
            Open
          </Button>
        )}
      </footer>
    </article>
  );
}

export function CommandHint({
  id,
  title,
  description,
  binding,
  tone = "accent",
  disabled = false,
  onRun,
}: CommandHintProps) {
  return (
    <button
      type="button"
      className={cx(
        widgetClass("command"),
        disabled && "v6-widget-command--disabled",
      )}
      disabled={disabled}
      onClick={onRun}
      aria-label={commandHintLabel(id, binding)}
    >
      <span className="v6-widget-command__title">{title}</span>
      {description !== undefined && (
        <span className="v6-widget-command__description">{description}</span>
      )}
      <span className="v6-widget-command__foot">
        <Badge tone={tone}>{id}</Badge>
        {binding !== undefined && binding.length > 0 && (
          <span className="v6-widget-command__binding">
            {bindingSegments(binding).map((part) => (
              <KeyCap key={part}>{part}</KeyCap>
            ))}
          </span>
        )}
      </span>
    </button>
  );
}

export function PreferencePanel({
  preferences,
  onChange,
  onReset,
  title = "Preferences",
}: PreferencePanelProps) {
  const options = preferenceOptions();
  return (
    <Panel
      title={title}
      description="Appearance, density, motion and language"
      className={widgetClass("preferences")}
      actions={
        onReset !== undefined && (
          <Button size="sm" variant="ghost" onClick={onReset}>
            Reset
          </Button>
        )
      }
    >
      <div className="v6-widget-preferences__grid">
        <label className="v6-widget-preferences__row">
          <span>Theme</span>
          <select
            aria-label="Theme"
            value={preferences.theme}
            onChange={(event) =>
              onChange({ theme: event.target.value as ThemeNameType })
            }
          >
            {options.themes.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="v6-widget-preferences__row">
          <span>Density</span>
          <select
            aria-label="Density"
            value={preferences.density}
            onChange={(event) =>
              onChange({ density: event.target.value as DensityType })
            }
          >
            {options.densities.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="v6-widget-preferences__row">
          <span>Motion</span>
          <select
            aria-label="Motion"
            value={preferences.motion}
            onChange={(event) =>
              onChange({ motion: event.target.value as MotionPolicyType })
            }
          >
            {options.motions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="v6-widget-preferences__row">
          <span>Locale</span>
          <select
            aria-label="Locale"
            value={preferences.locale}
            onChange={(event) =>
              onChange({ locale: event.target.value as LocaleType })
            }
          >
            {options.locales.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Divider label="Accessibility" />
      <Toggle
        label="Reduced motion"
        description="Minimize animation and transitions"
        checked={preferences.reducedMotion}
        onChange={(value) => onChange({ reducedMotion: value })}
      />
      <Toggle
        label="High contrast"
        description="Use maximum contrast colors"
        checked={preferences.highContrast}
        onChange={(value) => onChange({ highContrast: value })}
      />
    </Panel>
  );
}

export function ValidationList({
  issues,
  title = "Validation",
  onIssueClick,
  emptyLabel = "No validation issues",
}: ValidationListProps) {
  const groups = groupValidationIssues(issues);
  return (
    <Panel
      title={title}
      description={validationSummary(issues)}
      className={widgetClass("validation")}
    >
      {groups.length === 0 ? (
        <p className="v6-widget-validation__empty">{emptyLabel}</p>
      ) : (
        <ul className="v6-widget-validation__groups">
          {groups.map((group) => (
            <li key={group.code} className="v6-widget-validation__group">
              <div className="v6-widget-validation__group-head">
                <Badge tone={group.tone}>{group.code}</Badge>
                <span>{group.issues.length}</span>
              </div>
              <ul className="v6-widget-validation__issues">
                {group.issues.map((issue, index) => (
                  <li key={`${issue.code}-${index}`}>
                    <button
                      type="button"
                      className="v6-widget-validation__issue"
                      onClick={() => onIssueClick?.(issue)}
                    >
                      <span className="v6-widget-validation__path">
                        {validationPathLabel(issue)}
                      </span>
                      <span className="v6-widget-validation__message">
                        {issue.message}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

export function MetricTile({
  label,
  value,
  unit,
  delta,
  target,
  tone,
  description,
}: MetricTileProps) {
  const trend = delta === undefined ? null : metricTrend(delta);
  const percent =
    target === undefined ? null : metricPercent(Number(value), target);
  const resolvedTone =
    tone ?? (percent === null ? "accent" : progressToneFor(percent));
  return (
    <div
      className={cx(widgetClass("metric"), `v6-widget-metric--${resolvedTone}`)}
    >
      <div className="v6-widget-metric__label">{label}</div>
      <div className="v6-widget-metric__value">
        {formatMetricValue(value, unit)}
      </div>
      {trend !== null && (
        <div
          className={`v6-widget-metric__trend v6-widget-metric__trend--${trend.tone}`}
        >
          {trend.label}
        </div>
      )}
      {description !== undefined && (
        <p className="v6-widget-metric__description">{description}</p>
      )}
      {percent !== null && (
        <Progress
          value={percent}
          label={`${label} target`}
          tone={resolvedTone}
          showValue={false}
        />
      )}
    </div>
  );
}

export function QuickActions({
  actions,
  granted = Object.values(Capability),
  onRun,
  title = "Quick actions",
  columns = 2,
}: QuickActionsProps) {
  return (
    <Panel title={title} className={widgetClass("actions")}>
      <div
        className={`v6-widget-actions__grid v6-widget-actions__grid--${columns}`}
      >
        {actions.map((action) => {
          const enabled = quickActionEnabled(action, granted);
          return (
            <button
              key={action.id}
              type="button"
              className="v6-widget-actions__action"
              disabled={!enabled}
              aria-label={quickActionLabel(action)}
              onClick={() => onRun(action.id)}
            >
              {action.icon !== undefined && (
                <span className="v6-widget-actions__icon" aria-hidden="true">
                  {action.icon}
                </span>
              )}
              <span className="v6-widget-actions__label">{action.label}</span>
              {action.description !== undefined && (
                <span className="v6-widget-actions__description">
                  {action.description}
                </span>
              )}
            </button>
          );
        })}
      </div>
    </Panel>
  );
}

export function widgetInventory(): string[] {
  return [
    "health",
    "events",
    "entity",
    "command",
    "preferences",
    "validation",
    "metric",
    "actions",
  ];
}

export function healthWidgetTitle(title: string, status: string): string {
  return `${title}: ${status}`;
}

export function eventCountLabel(events: readonly EventRecord[]): string {
  return `${events.length} events`;
}

export function metricDescription(label: string, value: string): string {
  return `${label}: ${value}`;
}

export function preferenceCount(preferences: Preference): number {
  return Object.keys(preferences).length;
}

export function issueCodeList(issues: readonly ValidationIssue[]): string[] {
  return [...new Set(issues.map((issue) => issue.code))].sort();
}
