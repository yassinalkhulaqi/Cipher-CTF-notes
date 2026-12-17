import { useId } from "react";

import { KindBadge } from "./KindBadge";
import { allowedActions, findTransition } from "./triage";
import {
  ACTION_LABELS,
  STATE_LABELS,
  TriageAction,
  displayText,
  type CaptureItem,
  type ExpansionResult,
  type NoteTemplate,
} from "./types";

export interface ItemDetailProps {
  readonly item: CaptureItem | null;
  readonly templates?: readonly NoteTemplate[];
  readonly selectedTemplateId?: string;
  readonly expansion?: ExpansionResult | null;
  readonly reason?: string;
  readonly onReasonChange?: (reason: string) => void;
  readonly onTemplateChange?: (templateId: string) => void;
  readonly onTriage?: (action: TriageAction) => void;
  readonly onConvert?: () => void;
  readonly onExpand?: () => void;
}

export function detailMetadata(
  item: CaptureItem,
): Array<readonly [string, string]> {
  const entries: Array<readonly [string, string]> = [
    ["Kind", item.kind],
    ["State", item.state],
    ["Sequence", String(item.sequence)],
    ["Score", `${Math.round(item.score)}%`],
    ["Fingerprint", item.fingerprint.slice(0, 16) || "pending"],
    ["Revision", String(item.revision)],
    ["Source", item.source || "manual"],
  ];
  for (const key of Object.keys(item.metadata).sort()) {
    entries.push([key, item.metadata[key]]);
  }
  return entries;
}

export function ItemDetail({
  item,
  templates = [],
  selectedTemplateId = "",
  expansion = null,
  reason = "",
  onReasonChange,
  onTemplateChange,
  onTriage,
  onConvert,
  onExpand,
}: ItemDetailProps) {
  const reasonId = useId();
  const templateId = useId();

  if (!item) {
    return (
      <aside className="ci-detail ci-detail--empty" aria-label="Item detail">
        <p role="status">
          Select an item to inspect its metadata and preview a conversion.
        </p>
      </aside>
    );
  }

  const actions = allowedActions(item.state);

  return (
    <aside className="ci-detail" aria-label={`Detail for ${item.id}`}>
      <header className="ci-detail__header">
        <KindBadge kind={item.kind} score={item.score} />
        <span className="ci-chip" data-state={item.state}>
          {STATE_LABELS[item.state]}
        </span>
        <code className="ci-detail__id">{item.id}</code>
      </header>

      <pre className="ci-detail__text" tabIndex={0}>
        {displayText(item)}
      </pre>

      <dl className="ci-detail__meta">
        {detailMetadata(item).map(([label, value]) => (
          <div className="ci-detail__meta-row" key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>

      <div
        className="ci-detail__actions"
        role="group"
        aria-label="Triage actions"
      >
        {actions
          .filter((action) => action !== TriageAction.CONVERT)
          .map((action) => {
            const rule = findTransition(item.state, action);
            const needsReason = rule?.reasonRequired ?? false;
            return (
              <button
                key={action}
                type="button"
                className="ci-button"
                onClick={() => onTriage?.(action)}
                disabled={needsReason && !reason.trim()}
                title={
                  needsReason && !reason.trim()
                    ? "A reason is required"
                    : undefined
                }
              >
                {ACTION_LABELS[action]}
              </button>
            );
          })}
      </div>

      <label className="ci-field" htmlFor={reasonId}>
        <span className="ci-field__label">Reason (required to reject)</span>
        <input
          id={reasonId}
          className="ci-field__input"
          value={reason}
          maxLength={240}
          onChange={(event) => onReasonChange?.(event.target.value)}
        />
      </label>

      <div className="ci-detail__convert">
        <label className="ci-field" htmlFor={templateId}>
          <span className="ci-field__label">Note template</span>
          <select
            id={templateId}
            className="ci-field__input"
            value={selectedTemplateId}
            onChange={(event) => onTemplateChange?.(event.target.value)}
          >
            <option value="">Default for kind</option>
            {templates.map((template) => (
              <option key={template.id} value={template.id}>
                {template.name}
              </option>
            ))}
          </select>
        </label>
        <div className="ci-detail__convert-actions">
          <button type="button" className="ci-button" onClick={onExpand}>
            Preview conversion
          </button>
          <button
            type="button"
            className="ci-button ci-button--primary"
            onClick={onConvert}
            disabled={item.state !== "accepted"}
            title={
              item.state !== "accepted" ? "Accept the item first" : undefined
            }
          >
            Convert
          </button>
        </div>
      </div>

      {expansion ? (
        <section className="ci-preview" aria-label="Conversion preview">
          <h3 className="ci-preview__title">Conversion preview</h3>
          {expansion.issues.length ? (
            <ul className="ci-preview__issues" role="alert">
              {expansion.issues.map((issue) => (
                <li key={`${issue.code}-${issue.path}`}>
                  <strong>{issue.code}</strong> {issue.message}
                </li>
              ))}
            </ul>
          ) : null}
          {expansion.draft ? (
            <div className="ci-preview__draft">
              <p className="ci-preview__draft-title">{expansion.draft.title}</p>
              <ul className="ci-preview__tags" aria-label="Draft tags">
                {expansion.draft.tags.map((tag) => (
                  <li key={tag} className="ci-chip">
                    {tag}
                  </li>
                ))}
              </ul>
              <pre className="ci-preview__body">{expansion.draft.body}</pre>
              <p className="ci-preview__checksum">
                checksum {expansion.draft.checksum.slice(0, 16)}
              </p>
            </div>
          ) : null}
        </section>
      ) : null}
    </aside>
  );
}
