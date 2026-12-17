import { useMemo, type ReactElement } from "react";
import { Activity, Layers, Sparkles } from "lucide-react";

import "./timeline-activity.css";

import { CursorNav } from "./CursorNav";
import { DigestCard } from "./DigestCard";
import { ActivityHeatmap } from "./ActivityHeatmap";
import { TimelineFilters } from "./TimelineFilters";
import { TimelineList } from "./TimelineList";
import {
  currentPage,
  digestView,
  groupedView,
  heatmapView,
  useTimelineStore,
} from "./state";
import {
  ActivityKind,
  GroupField,
  Severity,
  filterDescribe,
  makeEvent,
  type ActivityEvent,
} from "./types";

export const DEMO_EVENTS: readonly ActivityEvent[] = [
  makeEvent({
    sequence: 1,
    kind: ActivityKind.CREATED,
    actor: "alice",
    subject: "engagement:acme",
    payload: { title: "ACME external", scope: "external" },
    date: "2026-01-05",
  }),
  makeEvent({
    sequence: 2,
    kind: ActivityKind.CREATED,
    actor: "alice",
    subject: "finding:web-01",
    payload: { title: "Reflected XSS", cvss: 6.1 },
    severity: Severity.WARNING,
    date: "2026-01-05",
  }),
  makeEvent({
    sequence: 3,
    kind: ActivityKind.EXECUTED,
    actor: "scanner",
    subject: "command:nuclei",
    payload: { target: "https://acme.example", templates: 42 },
    date: "2026-01-06",
  }),
  makeEvent({
    sequence: 4,
    kind: ActivityKind.UPDATED,
    actor: "bob",
    subject: "finding:web-01",
    payload: { status: "triaged", owner: "bob" },
    severity: Severity.SUCCESS,
    date: "2026-01-07",
  }),
  makeEvent({
    sequence: 5,
    kind: ActivityKind.FLAGGED,
    actor: "scanner",
    subject: "evidence:capture-2",
    payload: { reason: "secret detected", rule: "bearer" },
    severity: Severity.ERROR,
    date: "2026-01-07",
  }),
  makeEvent({
    sequence: 6,
    kind: ActivityKind.AUTH,
    actor: "bob",
    subject: "user:bob",
    payload: { result: "login", mfa: true },
    date: "2026-01-08",
  }),
  makeEvent({
    sequence: 7,
    kind: ActivityKind.RESOLVED,
    actor: "carol",
    subject: "finding:web-01",
    payload: { resolution: "patched", verified: true },
    severity: Severity.SUCCESS,
    date: "2026-01-09",
  }),
  makeEvent({
    sequence: 8,
    kind: ActivityKind.EXPORT,
    actor: "carol",
    subject: "report:acme-q1",
    payload: { format: "pdf", pages: 12 },
    date: "2026-01-09",
  }),
];

export function TimelineActivity(): ReactElement {
  const state = useTimelineStore();
  const dispatch = state.dispatch;
  const page = useMemo(() => currentPage(state), [state]);
  const grouping = useMemo(() => groupedView(state), [state]);
  const heatmap = useMemo(() => heatmapView(state), [state]);
  const digest = useMemo(() => digestView(state), [state]);

  return (
    <section className="ta-root" aria-labelledby="ta-title">
      <header className="ta-header">
        <div>
          <h2 id="ta-title" className="ta-title">
            <Activity aria-hidden="true" size={18} />
            Timeline &amp; activity
          </h2>
          <p className="ta-subtitle">
            {page.items.length} of {page.total} matching events ·{" "}
            {filterDescribe(state.filter)}
          </p>
        </div>
        <div className="ta-toolbar" role="group" aria-label="Timeline actions">
          <button
            type="button"
            className="ta-button"
            onClick={() =>
              dispatch({ type: "stream/replace", events: DEMO_EVENTS })
            }
          >
            <Sparkles aria-hidden="true" size={14} />
            Load demo stream
          </button>
          <button
            type="button"
            className="ta-button"
            disabled={state.events.length === 0}
            onClick={() => dispatch({ type: "stream/compact" })}
          >
            <Layers aria-hidden="true" size={14} />
            Compact stream
          </button>
        </div>
      </header>

      <TimelineFilters
        filter={state.filter}
        onChange={(filter) => dispatch({ type: "filter/set", filter })}
        onReset={() => dispatch({ type: "filter/reset" })}
      />

      <div className="ta-grid">
        <div className="ta-main">
          <CursorNav
            page={page}
            limit={state.cursor.limit}
            onNext={() => dispatch({ type: "page/next" })}
            onPrevious={() => dispatch({ type: "page/previous" })}
            onLimit={(limit) =>
              dispatch({ type: "cursor/set", cursor: { limit } })
            }
          />
          <TimelineList
            events={page.items}
            field={state.field}
            selected={state.selected}
            onFieldChange={(field: GroupField) =>
              dispatch({ type: "field/set", field })
            }
            onSelect={(sequence) =>
              dispatch({ type: "event/select", sequence })
            }
          />
        </div>
        <aside className="ta-side" aria-label="Activity insights">
          <DigestCard digest={digest} />
          <ActivityHeatmap heatmap={heatmap} />
        </aside>
      </div>

      <footer className="ta-footer">
        <span>{grouping.groups.length} groups</span>
        <span>{state.summaries.length} summaries</span>
        <span>revision {state.revision}</span>
      </footer>
    </section>
  );
}
