import {
  type ActivityEntry,
  type Engagement,
  type EngagementDigest,
  type EngagementQuery,
  MilestoneState,
  type Milestone,
  type Objective,
  type Priority,
  type ReportLink,
  type ScopeEntry,
  type SortDirection,
  type StateTransition,
  coercePriority,
  engagementRiskScore,
  isPriorityUrgent,
  milestoneStateLabel,
  objectiveStatusLabel,
  priorityWeight,
  querySummary as rawQuerySummary,
  scopeKindLabel,
  stateLabel as rawStateLabel,
  stateRank,
} from "./types";

export function stateLabel(state: Parameters<typeof rawStateLabel>[0]): string {
  return rawStateLabel(state);
}

export function formatTick(tick: number): string {
  if (!Number.isFinite(tick)) return "T000000";
  const safe = Math.max(0, Math.floor(tick));
  return `T${String(safe).padStart(6, "0")}`;
}

export function shortId(id: string, head = 6, tail = 4): string {
  const value = id.trim();
  if (value.length <= head + tail + 1) return value;
  return `${value.slice(0, head)}…${value.slice(value.length - tail)}`;
}

export function priorityRank(priority: Priority | string): number {
  return priorityWeight(coercePriority(priority));
}

export function priorityName(priority: Priority | string): string {
  return coercePriority(priority);
}

export function truncate(value: string, maximum: number): string {
  const limit = Math.max(1, Math.floor(maximum));
  if (value.length <= limit) return value;
  if (limit === 1) return "…";
  return `${value.slice(0, limit - 1)}…`;
}

export function pluralize(
  count: number,
  singular: string,
  plural = `${singular}s`,
): string {
  if (count === 1) return singular;
  if (plural === `${singular}s` && /[^aeiou]y$/i.test(singular)) {
    return `${singular.slice(0, -1)}ies`;
  }
  return plural;
}

export function sortBy<T>(
  items: readonly T[],
  selector: (item: T) => string | number,
  direction: SortDirection = "asc",
): T[] {
  const sorted = items.slice();
  sorted.sort((left, right) => {
    const first = selector(left);
    const second = selector(right);
    let result: number;
    if (typeof first === "number" && typeof second === "number") {
      result = first - second;
    } else {
      result = String(first).localeCompare(String(second));
    }
    return direction === "asc" ? result : -result;
  });
  return sorted;
}

export function formatProgress(ratio: number, width = 10): string {
  const bounded = Math.min(1, Math.max(0, Number.isFinite(ratio) ? ratio : 0));
  const cells = Math.max(1, Math.floor(width));
  const filled = Math.round(bounded * cells);
  const bar = "#".repeat(filled) + ".".repeat(cells - filled);
  return `${bar} ${formatPercent(bounded)}`;
}

export function formatPercent(ratio: number): string {
  const bounded = Math.min(1, Math.max(0, Number.isFinite(ratio) ? ratio : 0));
  return `${Math.round(bounded * 100)}%`;
}

export function formatCount(value: number): string {
  const safe = Number.isFinite(value) ? Math.max(0, Math.floor(value)) : 0;
  if (safe < 1000) return String(safe);
  return `${(safe / 1000).toFixed(1)}k`;
}

export function formatBytes(bytes: number): string {
  const safe = Number.isFinite(bytes) ? Math.max(0, Math.floor(bytes)) : 0;
  if (safe < 1024) return `${safe} B`;
  if (safe < 1024 * 1024) return `${(safe / 1024).toFixed(1)} KiB`;
  return `${(safe / (1024 * 1024)).toFixed(1)} MiB`;
}

export function formatCountLabel(count: number, label: string): string {
  return `${formatCount(count)} ${pluralize(count, label)}`;
}

export function formatTagList(tags: readonly string[], maximum = 3): string {
  if (tags.length === 0) return "no tags";
  const visible = tags.slice(0, Math.max(1, maximum)).join(", ");
  return tags.length > maximum
    ? `${visible} +${tags.length - maximum}`
    : visible;
}

export function formatOwner(owner: string): string {
  return owner.trim().length > 0 ? owner.trim().toLowerCase() : "unassigned";
}

export function formatActor(actor: string): string {
  return actor.trim().length > 0 ? actor.trim() : "system";
}

export function formatRiskBand(score: number): string {
  if (score >= 75) return "critical";
  if (score >= 40) return "elevated";
  if (score >= 15) return "moderate";
  return "low";
}

export function formatRiskText(score: number): string {
  return `${formatRiskBand(score)} (${Math.min(100, Math.max(0, Math.floor(score)))})`;
}

export function formatDelta(from: number, to: number): string {
  const difference = Math.trunc(to) - Math.trunc(from);
  if (difference === 0) return "±0";
  return difference > 0 ? `+${difference}` : String(difference);
}

export function formatTickRange(from: number, to: number): string {
  return `${formatTick(from)}–${formatTick(Math.max(from, to))}`;
}

export function formatAgeTicks(value: Engagement): string {
  const age = Math.max(0, value.updatedTick - value.createdTick);
  return `${formatCount(age)} ${pluralize(age, "tick")}`;
}

export function formatScopeValue(entry: ScopeEntry): string {
  const base = `${scopeKindLabel(entry.kind)} ${entry.value}`;
  return entry.excludes.length > 0
    ? `${base} (excludes ${formatTagList(entry.excludes, 2)})`
    : base;
}

export function formatObjectiveLine(objective: Objective): string {
  const status = objectiveStatusLabel(objective.status);
  const deps = objective.dependsOn.length;
  const suffix =
    deps > 0
      ? ` · ${deps} ${pluralize(deps, "dependency", "dependencies")}`
      : "";
  return `${formatTick(objective.createdTick)} ${status} ${objective.title}${suffix}`;
}

export function formatObjectiveProgress(done: number, total: number): string {
  if (total <= 0) return "no objectives";
  return `${done}/${total} ${pluralize(total, "objective")} done`;
}

export function formatMilestoneDue(
  milestone: Milestone,
  currentTick: number,
): string {
  if (milestone.state === MilestoneState.COMPLETE) return "complete";
  const remaining = milestone.dueTick - Math.max(0, currentTick);
  if (remaining <= 0) return "due now";
  return `in ${formatCount(remaining)} ${pluralize(remaining, "tick")}`;
}

export function formatMilestoneLine(
  milestone: Milestone,
  currentTick: number,
): string {
  return `${milestoneStateLabel(milestone.state)} · ${milestone.title} · ${formatMilestoneDue(milestone, currentTick)}`;
}

export function formatActivityLine(entry: ActivityEntry): string {
  const actor = formatActor(entry.actor);
  const detail =
    entry.detail.length > 0 ? ` — ${truncate(entry.detail, 64)}` : "";
  return `${formatTick(entry.tick)} ${entry.action} by ${actor}${detail}`;
}

export function formatTransitionLine(transition: StateTransition): string {
  const marker = transition.forced ? "forced" : "ordinary";
  const reason = transition.reason.length > 0 ? ` (${transition.reason})` : "";
  return `${formatTick(transition.tick)} ${rawStateLabel(transition.fromState)} → ${rawStateLabel(transition.toState)} · ${marker}${reason}`;
}

export function formatReportLine(report: ReportLink): string {
  const state = report.status.length > 0 ? report.status : "draft";
  return `${report.title} · ${state} · ${report.path}`;
}

export function formatDigestLine(digest: EngagementDigest): string {
  return [
    rawStateLabel(digest.state),
    formatObjectiveProgress(digest.doneCount, digest.objectiveCount),
    formatRiskText(digest.riskScore),
    formatPercent(digest.progress),
  ].join(" · ");
}

export function formatQuerySummary(query: EngagementQuery): string {
  return rawQuerySummary(query);
}

export function formatBoardHeading(state: string, count: number): string {
  return `${state} — ${formatCountLabel(count, "engagement")}`;
}

export function formatStatusBar(
  total: number,
  selected: number,
  filters: number,
  revision: number,
): string {
  return `${formatCount(total)} shown · ${formatCount(selected)} selected · ${formatCount(filters)} filters · r${revision}`;
}

export function formatBoardKey(state: string, index: number): string {
  return `${state.toLowerCase().replace(/[^a-z0-9]+/g, "-")}-${index}`;
}

export function formatInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "??";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function formatEnumToken(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export function formatKeyHint(key: string): string {
  const labels: Record<string, string> = {
    "/": "focus search",
    escape: "close panel",
    arrowleft: "previous card",
    arrowright: "next card",
    arrowup: "previous row",
    arrowdown: "next row",
    enter: "open card",
    " ": "select card",
  };
  return labels[key.toLowerCase()] ?? "activate";
}

export function formatShortcut(kind: string): string {
  switch (kind) {
    case "search":
      return "/";
    case "close":
      return "Esc";
    case "previous":
      return "←";
    case "next":
      return "→";
    case "select":
      return "Enter";
    case "undo":
      return "Ctrl+Z";
    case "redo":
      return "Ctrl+Shift+Z";
    default:
      return "?";
  }
}

export function formatIsoLikeTick(tick: number): string {
  const safe = Math.max(0, Math.floor(tick));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;
  return `${String(hours).padStart(2, "0")}:${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function formatSeverityChip(priority: Priority): string {
  return isPriorityUrgent(priority)
    ? `${priority} · urgent`
    : `${priority} · routine`;
}

export function formatStateOrder(states: readonly string[]): string {
  return states.map((state, index) => `${index + 1}.${state}`).join(" → ");
}

export function formatRankBadge(
  state: Parameters<typeof stateRank>[0],
): string {
  return `#${stateRank(state)}`;
}

export function formatRevision(revision: number): string {
  return `r${Math.max(1, Math.floor(revision))}`;
}

export function formatTickColumn(tick: number, width = 6): string {
  return String(Math.max(0, Math.floor(tick))).padStart(width, "0");
}

export function formatTruncation(value: string, maximum: number): boolean {
  return value.length > Math.max(1, maximum);
}

export function formatJoin(
  values: readonly string[],
  separator = ", ",
): string {
  return values.join(separator);
}

export function formatPair(key: string, value: string): string {
  return `${key}: ${value}`;
}

export function formatBulletList(values: readonly string[]): string {
  return values.map((item) => `• ${item}`).join("\n");
}

export function formatNumberList(values: readonly number[]): string {
  return values.map((value, index) => `${index + 1}) ${value}`).join("\n");
}

export function formatAlphaCode(index: number): string {
  const safe = Math.max(0, Math.floor(index));
  let value = safe;
  let code = "";
  do {
    code = String.fromCharCode(65 + (value % 26)) + code;
    value = Math.floor(value / 26) - 1;
  } while (value >= 0);
  return code;
}

export function formatQuoted(value: string): string {
  return `"${value.replace(/"/g, '\\"')}"`;
}

export function formatUpperToken(value: string): string {
  return formatEnumToken(value).toUpperCase().replace(/-/g, "_");
}

export function formatLowerToken(value: string): string {
  return formatEnumToken(value).replace(/-/g, "_");
}

export function formatPad(value: string, width: number): string {
  return value.length >= width
    ? value
    : value + " ".repeat(width - value.length);
}

export function formatPadStart(value: string, width: number): string {
  return value.length >= width
    ? value
    : " ".repeat(width - value.length) + value;
}

export function formatLine(width = 40, character = "—"): string {
  return character.repeat(Math.max(1, Math.floor(width)));
}

export function formatWrap(value: string, width = 40): string {
  const words = value.split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let current = "";
  for (const word of words) {
    if (current.length === 0) {
      current = word;
    } else if (current.length + 1 + word.length <= width) {
      current += ` ${word}`;
    } else {
      lines.push(current);
      current = word;
    }
  }
  if (current.length > 0) lines.push(current);
  return lines.join("\n");
}

export function formatIndent(value: string, spaces = 2): string {
  const pad = " ".repeat(Math.max(0, spaces));
  return value
    .split("\n")
    .map((line) => `${pad}${line}`)
    .join("\n");
}

export function formatTitleCase(value: string): string {
  return value
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

export function formatSlug(value: string): string {
  return formatEnumToken(value).replace(/-/g, "_");
}

export function formatComparison(left: string, right: string): string {
  const result = left.localeCompare(right);
  if (result < 0) return `${left} < ${right}`;
  if (result > 0) return `${left} > ${right}`;
  return `${left} = ${right}`;
}

export function formatBooleanLabel(value: boolean): string {
  return value ? "yes" : "no";
}

export function formatOptional(value: number | null, absent = "none"): string {
  return value === null ? absent : formatTick(value);
}

export function formatListLength(values: readonly unknown[]): string {
  return formatCountLabel(values.length, "item");
}

export function formatAverage(values: readonly number[]): string {
  if (values.length === 0) return "0.0";
  const sum = values.reduce((total, value) => total + value, 0);
  return (sum / values.length).toFixed(1);
}

export function formatSum(values: readonly number[]): string {
  return String(values.reduce((total, value) => total + value, 0));
}

export function formatMaximum(values: readonly number[]): number {
  return values.length === 0 ? 0 : Math.max(...values);
}

export function formatMinimum(values: readonly number[]): number {
  return values.length === 0 ? 0 : Math.min(...values);
}

export function formatClamped(
  value: number,
  low: number,
  high: number,
): number {
  return Math.min(high, Math.max(low, value));
}

export function formatTruncatedWords(value: string, words: number): string {
  const parts = value.trim().split(/\s+/).filter(Boolean);
  if (parts.length <= words) return value.trim();
  return `${parts.slice(0, Math.max(1, words)).join(" ")}…`;
}

export function formatStateChipText(
  state: Parameters<typeof rawStateLabel>[0],
): string {
  return formatUpperToken(rawStateLabel(state));
}

export function formatScopeSummary(entries: readonly ScopeEntry[]): string {
  if (entries.length === 0) return "no scope entries";
  const kinds = new Set(entries.map((entry) => entry.kind));
  return `${formatCountLabel(entries.length, "entry")} across ${kinds.size} ${pluralize(kinds.size, "kind")}`;
}

export function formatEvidenceSummary(count: number, withHash: number): string {
  return `${formatCountLabel(count, "artifact")} · ${withHash} hashed`;
}

export function formatRiskSummary(engagement: Engagement): string {
  return formatRiskText(engagementRiskScore(engagement));
}

export function formatDigestBlockers(digest: EngagementDigest): string {
  return digest.blockers.length === 0
    ? "ready"
    : `blocked: ${digest.blockers.join(", ")}`;
}

export function formatColumnKey(state: string): string {
  return formatLowerToken(state);
}

export function formatTableRow(cells: readonly string[]): string {
  return `| ${cells.join(" | ")} |`;
}

export function formatSeparator(cells: readonly string[]): string {
  return `| ${cells.map(() => "---").join(" | ")} |`;
}

export function formatKeyValueList(
  values: Readonly<Record<string, string>>,
): string {
  return Object.entries(values)
    .map(([key, value]) => formatPair(key, value))
    .join("\n");
}

export function formatOrdinal(value: number): string {
  const safe = Math.max(0, Math.floor(value));
  const mod100 = safe % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${safe}th`;
  switch (safe % 10) {
    case 1:
      return `${safe}st`;
    case 2:
      return `${safe}nd`;
    case 3:
      return `${safe}rd`;
    default:
      return `${safe}th`;
  }
}

export function formatTwoDigits(value: number): string {
  return String(Math.max(0, Math.floor(value))).padStart(2, "0");
}

export function formatBooleanValue(
  value: boolean,
  yes = "true",
  no = "false",
): string {
  return value ? yes : no;
}

export function formatHexColor(level: number): string {
  const safe = formatClamped(Math.floor(level), 0, 255);
  return `#${safe.toString(16).padStart(2, "0").repeat(3)}`;
}

export function formatDash(value: string): string {
  return value.trim().length === 0 ? "—" : value;
}

export function formatColonPair(key: string, value: string): string {
  return `${key}:${value}`;
}

export function formatRepeat(value: string, times: number): string {
  return value.repeat(Math.max(0, Math.floor(times)));
}
