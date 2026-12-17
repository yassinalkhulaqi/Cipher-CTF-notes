/**
 * Autosave snapshot storage for the frontend editor.
 *
 * Revisions come from one monotonic counter and are never reused, even after a
 * prune or a restore. Snapshots carry a checksum so a tampered or stale entry
 * can be rejected before it replaces the working document.
 */

import { diffDocuments, type DocumentDiff } from "./diff";
import {
  MAX_SNAPSHOTS,
  documentChecksum,
  stableChecksum,
  type BlockDocument,
} from "./types";

export interface EditorSnapshot {
  revision: number;
  label: string;
  checksum: string;
  document: BlockDocument;
}

export class SnapshotError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SnapshotError";
  }
}

export function snapshotChecksum(
  snapshot: Pick<EditorSnapshot, "revision" | "label" | "document">,
): string {
  return stableChecksum({
    revision: snapshot.revision,
    label: snapshot.label,
    document: snapshot.document,
  });
}

export function makeSnapshot(
  revision: number,
  document: BlockDocument,
  label = "",
): EditorSnapshot {
  if (!Number.isInteger(revision) || revision < 1) {
    throw new SnapshotError("Snapshot revision must be a positive integer");
  }
  const stamped: BlockDocument = { ...document, revision };
  const snapshot: EditorSnapshot = {
    revision,
    label,
    checksum: "",
    document: stamped,
  };
  return { ...snapshot, checksum: snapshotChecksum(snapshot) };
}

export function verifySnapshot(snapshot: EditorSnapshot): boolean {
  return snapshot.checksum === snapshotChecksum(snapshot);
}

export class SnapshotStore {
  private readonly byRevision = new Map<number, EditorSnapshot>();
  private nextRevision = 1;
  private keep: number;

  constructor(snapshots: readonly EditorSnapshot[] = [], keep = MAX_SNAPSHOTS) {
    if (!Number.isInteger(keep) || keep < 1) {
      throw new SnapshotError("keep must be a positive integer");
    }
    this.keep = keep;
    for (const snapshot of snapshots) {
      if (this.byRevision.has(snapshot.revision)) {
        throw new SnapshotError(`Duplicate revision: ${snapshot.revision}`);
      }
      if (!verifySnapshot(snapshot)) {
        throw new SnapshotError(
          `Checksum mismatch at revision ${snapshot.revision}`,
        );
      }
      this.byRevision.set(snapshot.revision, snapshot);
    }
    this.nextRevision = Math.max(0, ...this.byRevision.keys()) + 1;
    this.pruneToKeep();
  }

  get size(): number {
    return this.byRevision.size;
  }

  revisions(): number[] {
    return [...this.byRevision.keys()].sort((left, right) => left - right);
  }

  snapshots(): EditorSnapshot[] {
    return this.revisions().map(
      (revision) => this.byRevision.get(revision) as EditorSnapshot,
    );
  }

  get(revision: number): EditorSnapshot | undefined {
    return this.byRevision.get(revision);
  }

  require(revision: number): EditorSnapshot {
    const snapshot = this.byRevision.get(revision);
    if (!snapshot) throw new SnapshotError(`Unknown revision: ${revision}`);
    return snapshot;
  }

  latest(): EditorSnapshot | undefined {
    const revisions = this.revisions();
    return revisions.length > 0
      ? this.byRevision.get(revisions[revisions.length - 1])
      : undefined;
  }

  first(): EditorSnapshot | undefined {
    const revisions = this.revisions();
    return revisions.length > 0 ? this.byRevision.get(revisions[0]) : undefined;
  }

  record(document: BlockDocument, label = ""): EditorSnapshot {
    const snapshot = makeSnapshot(this.nextRevision, document, label);
    this.byRevision.set(snapshot.revision, snapshot);
    this.nextRevision += 1;
    this.pruneToKeep();
    return snapshot;
  }

  restore(revision: number): BlockDocument {
    return this.require(revision).document;
  }

  diff(older: number, newer: number): DocumentDiff {
    const [first, second] = [older, newer].sort((left, right) => left - right);
    return diffDocuments(
      this.require(first).document,
      this.require(second).document,
    );
  }

  prune(keep?: number): number[] {
    if (keep !== undefined) {
      if (!Number.isInteger(keep) || keep < 1) {
        throw new SnapshotError("keep must be a positive integer");
      }
      this.keep = keep;
    }
    return this.pruneToKeep();
  }

  private pruneToKeep(): number[] {
    const revisions = this.revisions();
    const excess = revisions.length - this.keep;
    if (excess <= 0) return [];
    const removed = revisions.slice(0, excess);
    for (const revision of removed) this.byRevision.delete(revision);
    return removed;
  }

  clear(): void {
    this.byRevision.clear();
  }

  export(): EditorSnapshot[] {
    return this.snapshots();
  }

  static fromExport(
    entries: readonly EditorSnapshot[],
    keep = MAX_SNAPSHOTS,
  ): SnapshotStore {
    return new SnapshotStore(entries, keep);
  }
}

export function documentMatchesSnapshot(
  document: BlockDocument,
  snapshot: EditorSnapshot,
): boolean {
  return documentChecksum(document) === documentChecksum(snapshot.document);
}
