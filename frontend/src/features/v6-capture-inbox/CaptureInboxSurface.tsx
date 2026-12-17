import { useId, useMemo, useState } from "react";

import { CaptureBar } from "./CaptureBar";
import { InboxList } from "./InboxList";
import { ItemDetail } from "./ItemDetail";
import { classifyCapture } from "./parse";
import { duplicateCounts } from "./selectors";
import { useInboxStore, visibleOf } from "./state";
import {
  BUILTIN_TEMPLATES,
  defaultTemplateFor,
  expandTemplate,
  templateFor,
} from "./templates";
import {
  CAPTURE_KINDS,
  KIND_LABELS,
  SORT_ORDERS,
  STATE_LABELS,
  TRIAGE_STATES,
  TriageAction,
  type CaptureKind,
  type SortOrder,
  type TriageState,
} from "./types";

import "./capture-inbox.css";

export interface SurfaceShortcut {
  readonly key: string;
  readonly label: string;
  readonly description: string;
}

export const INBOX_SHORTCUTS: readonly SurfaceShortcut[] = [
  { key: "j", label: "j", description: "Next item" },
  { key: "k", label: "k", description: "Previous item" },
  { key: "a", label: "a", description: "Accept" },
  { key: "r", label: "r", description: "Reject (needs a reason)" },
  { key: "s", label: "s", description: "Snooze" },
  { key: "w", label: "w", description: "Wake" },
  { key: "c", label: "c", description: "Convert" },
  { key: "o", label: "o", description: "Reopen" },
];

export interface CaptureInboxSurfaceProps {
  readonly title?: string;
  readonly subtitle?: string;
}

export function surfaceTitle(title?: string): string {
  return title?.trim() || "Capture inbox";
}

export function surfaceSubtitle(subtitle?: string): string {
  return subtitle?.trim() || "Universal capture and triage";
}

export function CaptureInboxSurface({
  title,
  subtitle,
}: CaptureInboxSurfaceProps) {
  const inbox = useInboxStore();
  const searchId = useId();
  const kindId = useId();
  const stateId = useId();
  const sortId = useId();
  const [templateId, setTemplateId] = useState("");
  const [reason, setReason] = useState("");
  const [previewOpen, setPreviewOpen] = useState(false);

  const visible = useMemo(() => visibleOf(inbox), [inbox]);
  const selected =
    visible[Math.min(inbox.selectedIndex, Math.max(0, visible.length - 1))] ??
    null;
  const preview = useMemo(
    () => (inbox.draft.trim() ? classifyCapture(inbox.draft) : []),
    [inbox.draft],
  );
  const duplicates = useMemo(
    () => duplicateCounts(inbox.duplicates),
    [inbox.duplicates],
  );
  const expansion = useMemo(() => {
    if (!selected || !previewOpen) return null;
    const template = templateId
      ? templateFor(templateId)
      : defaultTemplateFor(selected.kind);
    if (!template) return null;
    return expandTemplate(template, selected);
  }, [selected, templateId, previewOpen]);

  const triage = (action: TriageAction) => {
    inbox.dispatch({ type: "triage", action, reason });
    if (action !== TriageAction.REJECT) setReason("");
  };

  return (
    <section className="ci-surface" aria-label={surfaceTitle(title)}>
      <header className="ci-surface__header">
        <div>
          <h2 className="ci-surface__title">{surfaceTitle(title)}</h2>
          <p className="ci-surface__subtitle">{surfaceSubtitle(subtitle)}</p>
        </div>
        <dl className="ci-surface__counters" aria-label="Inbox counters">
          <div>
            <dt>Items</dt>
            <dd>{inbox.items.length}</dd>
          </div>
          <div>
            <dt>Visible</dt>
            <dd>{visible.length}</dd>
          </div>
          <div>
            <dt>Duplicates</dt>
            <dd>{inbox.duplicates.length}</dd>
          </div>
          <div>
            <dt>Audit</dt>
            <dd>{inbox.audit.length}</dd>
          </div>
        </dl>
      </header>

      <div
        className="ci-surface__filters"
        role="search"
        aria-label="Inbox filters"
      >
        <label htmlFor={searchId}>Search</label>
        <input
          id={searchId}
          className="ci-field__input"
          value={inbox.query}
          placeholder="text, kind, state or tag"
          onChange={(event) =>
            inbox.dispatch({ type: "filter/query", query: event.target.value })
          }
        />
        <label htmlFor={kindId}>Kind</label>
        <select
          id={kindId}
          className="ci-field__input"
          value={inbox.filterKind}
          onChange={(event) =>
            inbox.dispatch({
              type: "filter/kind",
              kind: event.target.value as CaptureKind | "all",
            })
          }
        >
          <option value="all">All kinds</option>
          {CAPTURE_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {KIND_LABELS[kind]}
            </option>
          ))}
        </select>
        <label htmlFor={stateId}>State</label>
        <select
          id={stateId}
          className="ci-field__input"
          value={inbox.filterState}
          onChange={(event) =>
            inbox.dispatch({
              type: "filter/state",
              state: event.target.value as TriageState | "all",
            })
          }
        >
          <option value="all">All states</option>
          {TRIAGE_STATES.map((state) => (
            <option key={state} value={state}>
              {STATE_LABELS[state]}
            </option>
          ))}
        </select>
        <label htmlFor={sortId}>Sort</label>
        <select
          id={sortId}
          className="ci-field__input"
          value={inbox.sort}
          onChange={(event) =>
            inbox.dispatch({
              type: "filter/sort",
              sort: event.target.value as SortOrder,
            })
          }
        >
          {SORT_ORDERS.map((sort) => (
            <option key={sort} value={sort}>
              {sort}
            </option>
          ))}
        </select>
      </div>

      <div className="ci-surface__grid">
        <div className="ci-surface__capture">
          <CaptureBar
            value={inbox.draft}
            candidates={preview}
            onChange={(text) => inbox.dispatch({ type: "draft", text })}
            onSubmit={() => inbox.dispatch({ type: "capture" })}
          />
          <div
            className="ci-surface__batch"
            role="group"
            aria-label="Batch triage"
          >
            <button
              type="button"
              className="ci-button"
              onClick={() =>
                inbox.dispatch({
                  type: "batch",
                  action: TriageAction.ACCEPT,
                  reason,
                })
              }
            >
              Accept visible
            </button>
            <button
              type="button"
              className="ci-button"
              onClick={() =>
                inbox.dispatch({
                  type: "batch",
                  action: TriageAction.SNOOZE,
                  reason,
                })
              }
            >
              Snooze visible
            </button>
          </div>
          <ul className="ci-surface__shortcuts" aria-label="Keyboard shortcuts">
            {INBOX_SHORTCUTS.map((shortcut) => (
              <li key={shortcut.key}>
                <kbd>{shortcut.label}</kbd> {shortcut.description}
              </li>
            ))}
          </ul>
        </div>

        <InboxList
          items={visible}
          selectedIndex={inbox.selectedIndex}
          duplicateCounts={duplicates}
          onSelect={(index) => inbox.dispatch({ type: "select", index })}
          onTriage={triage}
        />

        <ItemDetail
          item={selected}
          templates={BUILTIN_TEMPLATES}
          selectedTemplateId={templateId}
          expansion={expansion}
          reason={reason}
          onReasonChange={setReason}
          onTemplateChange={setTemplateId}
          onTriage={triage}
          onConvert={() => inbox.dispatch({ type: "convert", templateId })}
          onExpand={() => setPreviewOpen(true)}
        />
      </div>

      <p className="ci-surface__status" role="status" aria-live="polite">
        {inbox.status}
      </p>
    </section>
  );
}
