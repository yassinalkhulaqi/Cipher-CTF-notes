/**
 * Conflict resolution panel.
 *
 * Each conflict is a fieldset with a radio group (one option per strategy) and
 * an optional rename target. Selections are reported immediately through
 * `onResolve`, so the panel never owns authoritative state and stays in sync
 * with the plan in the store. Refs move to the next conflict after a decision
 * so keyboard users can work top to bottom.
 */

import { useRef, useState } from "react";

import {
  resolutionDescription,
  resolutionLabel,
  suggestResolution,
} from "./archive";
import { RESOLUTION_STRATEGIES, ResolutionStrategy } from "./types";
import type { RestoreEntry, RestorePlan } from "./types";

export interface ConflictPanelProps {
  plan: RestorePlan;
  onResolve: (
    path: string,
    strategy: ResolutionStrategy,
    targetPath?: string,
  ) => void;
  onResolveAll?: (strategy: ResolutionStrategy) => void;
}

function ConflictFieldset({
  entry,
  index,
  onResolve,
}: {
  entry: RestoreEntry;
  index: number;
  onResolve: ConflictPanelProps["onResolve"];
}) {
  const suggested = suggestResolution(entry);
  const [target, setTarget] = useState(entry.targetPath);
  const renameInput = useRef<HTMLInputElement>(null);
  const groupName = `v6p-resolution-${index}`;
  const renameSelected = entry.resolution === ResolutionStrategy.RENAME_BOTH;

  return (
    <fieldset className="v6p-conflict" data-path={entry.path}>
      <legend className="v6p-conflict-legend">
        <span className="v6p-conflict-path">{entry.path}</span>
        <span className="v6p-conflict-meta">
          local r{entry.localRevision} vs archive r{entry.archiveRevision}
        </span>
      </legend>
      <div
        className="v6p-radio-row"
        role="radiogroup"
        aria-label={`Resolution for ${entry.path}`}
      >
        {RESOLUTION_STRATEGIES.map((strategy) => (
          <label key={strategy} className="v6p-radio">
            <input
              type="radio"
              name={groupName}
              value={strategy}
              checked={entry.resolution === strategy}
              onChange={() => {
                onResolve(
                  entry.path,
                  strategy,
                  strategy === "rename-both" ? target : undefined,
                );
                if (strategy === "rename-both") renameInput.current?.focus();
              }}
            />
            <span>
              {resolutionLabel(strategy)}
              {strategy === suggested ? (
                <em className="v6p-suggested"> suggested</em>
              ) : null}
            </span>
          </label>
        ))}
      </div>
      <p className="v6p-conflict-help">
        {resolutionDescription(entry.resolution ?? suggested)}
      </p>
      {renameSelected ? (
        <div className="v6p-field">
          <label htmlFor={`${groupName}-target`}>Archive copy path</label>
          <input
            id={`${groupName}-target`}
            ref={renameInput}
            type="text"
            value={target}
            onChange={(event) => setTarget(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                onResolve(entry.path, ResolutionStrategy.RENAME_BOTH, target);
              }
            }}
            onBlur={() => {
              if (target !== entry.targetPath) {
                onResolve(entry.path, ResolutionStrategy.RENAME_BOTH, target);
              }
            }}
          />
        </div>
      ) : null}
    </fieldset>
  );
}

export function ConflictPanel({
  plan,
  onResolve,
  onResolveAll,
}: ConflictPanelProps) {
  const conflicts = plan.entries.filter((entry) => entry.kind === "conflict");
  if (conflicts.length === 0) {
    return (
      <p className="v6p-empty">
        No conflicts: the plan can be applied directly.
      </p>
    );
  }
  return (
    <section className="v6p-conflicts" aria-label="Conflicts">
      {onResolveAll ? (
        <div className="v6p-conflict-toolbar">
          <span>{plan.pending} unresolved</span>
          {RESOLUTION_STRATEGIES.map((strategy) => (
            <button
              key={strategy}
              type="button"
              className="v6p-button v6p-button-secondary"
              onClick={() => onResolveAll(strategy)}
            >
              Resolve all: {resolutionLabel(strategy)}
            </button>
          ))}
        </div>
      ) : null}
      {conflicts.map((entry, index) => (
        <ConflictFieldset
          key={entry.path}
          entry={entry}
          index={index}
          onResolve={onResolve}
        />
      ))}
    </section>
  );
}
