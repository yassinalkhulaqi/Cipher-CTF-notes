/** Detail inspector with grouped fields and reveal controls. */

import { useMemo, useState } from "react";

import type { InspectorField } from "./types";

export interface InspectorProps {
  fields: InspectorField[];
  reveal?: boolean;
  onToggleReveal?: (reveal: boolean) => void;
  title?: string;
}

export interface InspectorGroup {
  name: string;
  fields: InspectorField[];
  sensitiveCount: number;
}

export function groupFields(fields: InspectorField[]): InspectorGroup[] {
  const groups = new Map<string, InspectorField[]>();
  for (const field of fields) {
    const rows = groups.get(field.group) ?? [];
    rows.push(field);
    groups.set(field.group, rows);
  }
  return [...groups.entries()]
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([name, rows]) => ({
      name,
      fields: rows,
      sensitiveCount: rows.filter((field) => field.sensitive).length,
    }));
}

export function displayField(field: InspectorField, reveal: boolean): string {
  if (field.sensitive && !reveal) return "••••••••";
  return field.value || "—";
}

function FieldRow({
  field,
  reveal,
}: {
  field: InspectorField;
  reveal: boolean;
}) {
  return (
    <div className={`v5-insp-row${field.sensitive ? " is-sensitive" : ""}`}>
      <dt className="v5-insp-label">{field.label}</dt>
      <dd className="v5-insp-value" data-kind={field.kind}>
        {displayField(field, reveal)}
        {field.sensitive && (
          <span className="v5-insp-lock" aria-label="Sensitive value">
            ●
          </span>
        )}
      </dd>
    </div>
  );
}

export function Inspector({
  fields,
  reveal = false,
  onToggleReveal,
  title = "Inspector",
}: InspectorProps) {
  const [internalReveal, setInternalReveal] = useState(reveal);
  const shown = onToggleReveal ? reveal : internalReveal;
  const groups = useMemo(() => groupFields(fields), [fields]);
  const sensitive = fields.filter((field) => field.sensitive).length;

  const toggle = () => {
    const next = !shown;
    setInternalReveal(next);
    onToggleReveal?.(next);
  };

  return (
    <div className="v5-insp-root">
      <header className="v5-insp-head">
        <strong>{title}</strong>
        <span className="v5-insp-count">{fields.length} fields</span>
      </header>
      {sensitive > 0 && (
        <button type="button" className="v5-insp-reveal" onClick={toggle}>
          {shown
            ? "Hide sensitive values"
            : `Reveal ${sensitive} sensitive values`}
        </button>
      )}
      <div className="v5-insp-body v5-scroll">
        {groups.map((group) => (
          <section className="v5-insp-group" key={group.name}>
            <h3 className="v5-insp-group-title">
              {group.name}
              {group.sensitiveCount > 0 && (
                <span className="v5-chip v5-chip--warning">
                  {group.sensitiveCount} locked
                </span>
              )}
            </h3>
            <dl className="v5-insp-list">
              {group.fields.map((field) => (
                <FieldRow
                  key={`${field.group}:${field.label}`}
                  field={field}
                  reveal={shown}
                />
              ))}
            </dl>
          </section>
        ))}
        {fields.length === 0 && (
          <div className="v5-insp-empty">
            <strong>Nothing selected</strong>
            <span>Select a row to inspect its properties.</span>
          </div>
        )}
      </div>
    </div>
  );
}

export function inspectorSummary(fields: InspectorField[]): string {
  const sensitive = fields.filter((field) => field.sensitive).length;
  return `${fields.length} fields, ${sensitive} sensitive`;
}

export function sortFields(fields: InspectorField[]): InspectorField[] {
  return [...fields].sort(
    (left, right) =>
      left.group.localeCompare(right.group) ||
      Number(right.sensitive) - Number(left.sensitive) ||
      left.label.localeCompare(right.label),
  );
}

export function fieldKindCounts(
  fields: InspectorField[],
): Record<InspectorField["kind"], number> {
  const counts: Record<InspectorField["kind"], number> = {
    text: 0,
    number: 0,
    date: 0,
    boolean: 0,
  };
  for (const field of fields) counts[field.kind] += 1;
  return counts;
}
