/**
 * Accessible restore-diff table.
 *
 * Rows are read-only data; the path cell contains a button so keyboard users
 * can select a row and screen readers announce it as an action rather than as
 * an interactive table row (which has no reliable role).
 */

import { diffLabel, diffTone } from "./archive";
import { shortDigest } from "./types";
import type { RestoreEntry, RestorePlan } from "./types";

export interface DiffTableProps {
  plan: RestorePlan;
  selectedPath?: string | null;
  onSelect?: (path: string) => void;
}

function revisionLabel(local: number, archive: number): string {
  if (local === 0) return `archive r${archive}`;
  if (archive === 0) return `local r${local}`;
  return `r${local} → r${archive}`;
}

function resolutionLabel(entry: RestoreEntry): string {
  if (entry.kind !== "conflict") return "—";
  return entry.resolution === null ? "Needs decision" : entry.resolution;
}

export function DiffTable({ plan, selectedPath, onSelect }: DiffTableProps) {
  return (
    <div className="v6p-table-wrap">
      <table className="v6p-table">
        <caption className="v6p-table-caption">
          Restore diff for {plan.total} path{plan.total === 1 ? "" : "s"}
        </caption>
        <thead>
          <tr>
            <th scope="col">Path</th>
            <th scope="col">Status</th>
            <th scope="col">Local</th>
            <th scope="col">Archive</th>
            <th scope="col">Revisions</th>
            <th scope="col">Resolution</th>
          </tr>
        </thead>
        <tbody>
          {plan.entries.map((entry) => {
            const selected = entry.path === selectedPath;
            const tone = diffTone(entry.kind);
            return (
              <tr
                key={entry.path}
                className={selected ? "v6p-row v6p-row-selected" : "v6p-row"}
                data-kind={entry.kind}
                aria-selected={selected}
              >
                <th scope="row">
                  <button
                    type="button"
                    className="v6p-path-button"
                    onClick={() => onSelect?.(entry.path)}
                    aria-pressed={selected}
                  >
                    {entry.path}
                  </button>
                  <span className="v6p-collection">{entry.collection}</span>
                </th>
                <td>
                  <span className={`v6p-badge v6p-tone-${tone}`}>
                    {diffLabel(entry.kind)}
                  </span>
                </td>
                <td className="v6p-digest">{shortDigest(entry.localSha256)}</td>
                <td className="v6p-digest">
                  {shortDigest(entry.archiveSha256)}
                </td>
                <td className="v6p-revisions">
                  {revisionLabel(entry.localRevision, entry.archiveRevision)}
                </td>
                <td>{resolutionLabel(entry)}</td>
              </tr>
            );
          })}
          {plan.entries.length === 0 ? (
            <tr>
              <td colSpan={6} className="v6p-empty">
                No paths differ between the archive and the vault.
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
