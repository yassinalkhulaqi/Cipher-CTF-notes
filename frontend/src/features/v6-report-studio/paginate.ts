/**
 * Deterministic pagination for the report studio preview.
 *
 * The engine mirrors `src/redscribe/v6/report_studio/layout.py`: blocks are
 * measured in body line units, flowed into fixed-capacity pages, split with
 * widow/orphan policies and section-aware breaks, and TOC page numbers are
 * shifted by the cover and TOC page count. It is a pure function of the
 * document and theme, so repeated calls return identical structures.
 */

import {
  bodyWidthChars,
  measureBlock,
  pageCapacity,
  wrapText,
  type BlockMeasure,
} from "./measure";
import {
  DEFAULT_ORPHAN_LINES,
  DEFAULT_WIDOW_LINES,
  type ComposedSection,
  type HeadingBlock,
  type OverflowNotice,
  type PageKind,
  type Pagination,
  type PlacedBlock,
  type ReportBlock,
  type ReportDocument,
  type ReportPage,
  type Theme,
  type TocEntry,
} from "./types";

export const TOC_TITLE_LINES = 2;

export interface FlowEntry {
  readonly sectionId: string;
  readonly pageKind: PageKind;
  readonly block: ReportBlock;
  readonly startsSection: boolean;
  readonly pageBreakBefore: boolean;
}

export interface FlowResult {
  readonly pages: readonly ReportPage[];
  readonly sectionPages: Readonly<Record<string, number>>;
  readonly overflow: readonly OverflowNotice[];
  readonly totalLines: number;
}

export function composeDocument(document: ReportDocument): ComposedSection[] {
  const content: ComposedSection[] = document.sections.map((section) => ({
    sectionId: section.id,
    title: section.title,
    level: section.level,
    pageKind: "content",
    blocks: section.blocks,
    pageBreakBefore: section.pageBreakBefore,
  }));
  const appendix: ComposedSection[] = document.appendix.map(
    (section, index) => ({
      sectionId: section.id,
      title: section.title,
      level: section.level,
      pageKind: "appendix",
      blocks: section.blocks,
      pageBreakBefore: section.pageBreakBefore || index === 0,
    }),
  );
  return [...content, ...appendix];
}

export function sectionHeading(section: ComposedSection): HeadingBlock {
  return {
    blockId: `section-title-${section.sectionId}`,
    kind: "heading",
    text: section.title,
    level: section.level,
  };
}

export function buildFlow(sections: readonly ComposedSection[]): FlowEntry[] {
  const entries: FlowEntry[] = [];
  for (const section of sections) {
    entries.push({
      sectionId: section.sectionId,
      pageKind: section.pageKind,
      block: sectionHeading(section),
      startsSection: true,
      pageBreakBefore: section.pageBreakBefore,
    });
    for (const block of section.blocks) {
      entries.push({
        sectionId: section.sectionId,
        pageKind: section.pageKind,
        block,
        startsSection: false,
        pageBreakBefore: false,
      });
    }
  }
  return entries;
}

export function splitPlan(
  lines: number,
  firstAvailable: number,
  capacity: number,
  widow: number,
  orphan: number,
): number[] {
  if (lines < 1 || capacity < 1) return [];
  const effectiveWidow = Math.max(1, Math.min(widow, capacity));
  const effectiveOrphan = Math.max(1, Math.min(orphan, capacity));
  const chunks: number[] = [];
  let remaining = lines;
  let available = firstAvailable;
  while (remaining > available) {
    let take = available;
    if (take < effectiveOrphan) return [];
    let rest = remaining - take;
    if (rest > 0 && rest < effectiveWidow && take > effectiveOrphan) {
      take = remaining - effectiveWidow;
      rest = effectiveWidow;
    }
    chunks.push(take);
    remaining = rest;
    available = capacity;
  }
  chunks.push(remaining);
  return chunks;
}

export function flowPages(
  flow: readonly FlowEntry[],
  theme: Theme,
  document: ReportDocument,
): FlowResult {
  const capacity = pageCapacity(theme, document.layout);
  const widow = Math.max(1, Math.min(document.widowLines, capacity));
  const orphan = Math.max(1, Math.min(document.orphanLines, capacity));
  const pages: ReportPage[] = [];
  let current: PlacedBlock[] = [];
  let currentKind: PageKind = "content";
  let used = 0;
  const sectionPages: Record<string, number> = {};
  const overflow: OverflowNotice[] = [];
  let pendingSection: string | null = null;
  let appendixStarted = false;
  let totalLines = 0;

  const flush = (): void => {
    if (current.length === 0) return;
    pages.push({
      number: pages.length + 1,
      kind: currentKind,
      blocks: [...current],
      capacity,
      numbered: true,
    });
    current = [];
    used = 0;
    currentKind = "content";
  };

  const place = (fragment: PlacedBlock, kind: PageKind): void => {
    if (current.length === 0) currentKind = kind;
    current.push(fragment);
    used += fragment.lines;
    totalLines += fragment.lines;
  };

  flow.forEach((entry, index) => {
    const measure: BlockMeasure = measureBlock(
      entry.block,
      theme,
      document.layout,
    );
    if (measure.kind === "page_break") {
      flush();
      return;
    }
    if (
      entry.pageBreakBefore ||
      (entry.pageKind === "appendix" && !appendixStarted)
    ) {
      flush();
      if (entry.pageKind === "appendix") appendixStarted = true;
    }
    if (entry.startsSection) pendingSection = entry.sectionId;
    if (measure.keepWithNext && index + 1 < flow.length) {
      const following = measureBlock(
        flow[index + 1].block,
        theme,
        document.layout,
      );
      const needed = measure.lines + Math.min(following.lines, 2);
      if (used > 0 && used + needed > capacity) flush();
    }
    const remaining = capacity - used;
    if (measure.lines <= remaining) {
      place(
        {
          blockId: measure.blockId,
          kind: measure.kind,
          lines: measure.lines,
          sectionId: entry.sectionId,
          part: 1,
          parts: 1,
        },
        entry.pageKind,
      );
    } else if (!measure.splittable) {
      if (used > 0) flush();
      if (measure.lines > capacity) {
        overflow.push({
          blockId: measure.blockId,
          reason: "Block exceeds one page and cannot be split",
          lines: measure.lines,
          capacity,
        });
        place(
          {
            blockId: measure.blockId,
            kind: measure.kind,
            lines: capacity,
            sectionId: entry.sectionId,
            part: 1,
            parts: 1,
          },
          entry.pageKind,
        );
      } else {
        place(
          {
            blockId: measure.blockId,
            kind: measure.kind,
            lines: measure.lines,
            sectionId: entry.sectionId,
            part: 1,
            parts: 1,
          },
          entry.pageKind,
        );
      }
    } else {
      let chunks = splitPlan(
        measure.lines,
        capacity - used,
        capacity,
        widow,
        orphan,
      );
      if (chunks.length === 0) {
        flush();
        chunks = splitPlan(measure.lines, capacity, capacity, widow, orphan);
      }
      const parts = Math.max(1, chunks.length);
      chunks.forEach((chunk, chunkIndex) => {
        if (used + chunk > capacity && used > 0) flush();
        place(
          {
            blockId: measure.blockId,
            kind: measure.kind,
            lines: chunk,
            sectionId: entry.sectionId,
            part: chunkIndex + 1,
            parts,
          },
          entry.pageKind,
        );
      });
    }
    if (pendingSection !== null && current.length > 0) {
      sectionPages[pendingSection] = pages.length + 1;
      pendingSection = null;
    }
  });
  flush();
  return { pages, sectionPages, overflow, totalLines };
}

export function tocLineCount(
  entries: readonly TocEntry[],
  theme: Theme,
  document: ReportDocument,
): number {
  const width = bodyWidthChars(theme, document.layout);
  let lines = TOC_TITLE_LINES;
  for (const entry of entries) {
    const indent = (entry.level - 1) * 2;
    const label = `${entry.title} ${entry.page}`;
    lines += wrapText(label, Math.max(8, width - indent)).length;
  }
  return lines;
}

export function tocPageCount(
  entries: readonly TocEntry[],
  theme: Theme,
  document: ReportDocument,
): number {
  if (entries.length === 0) return 0;
  const capacity = pageCapacity(theme, document.layout);
  return Math.max(
    1,
    Math.ceil(tocLineCount(entries, theme, document) / capacity),
  );
}

export function tocEntriesFor(
  sections: readonly ComposedSection[],
  sectionPages: Readonly<Record<string, number>>,
  offset: number,
): TocEntry[] {
  const entries: TocEntry[] = [];
  for (const section of sections) {
    const page = sectionPages[section.sectionId];
    if (page === undefined) continue;
    entries.push({
      sectionId: section.sectionId,
      title: section.title,
      page: offset + page,
      level: section.level,
      appendix: section.pageKind === "appendix",
    });
  }
  return entries;
}

export function paginateDocument(
  document: ReportDocument,
  theme: Theme,
): Pagination {
  const sections = composeDocument(document);
  const flow = buildFlow(sections);
  const result = flowPages(flow, theme, document);
  const coverPages = document.includeCover ? 1 : 0;
  let tocPages = 0;
  let entries: TocEntry[] = [];
  if (document.includeToc) {
    for (let attempt = 0; attempt < 8; attempt += 1) {
      entries = tocEntriesFor(
        sections,
        result.sectionPages,
        coverPages + tocPages,
      );
      const needed = tocPageCount(entries, theme, document);
      if (needed === tocPages) break;
      tocPages = needed;
    }
    entries = tocEntriesFor(
      sections,
      result.sectionPages,
      coverPages + tocPages,
    );
  }
  const offset = coverPages + tocPages;
  const capacity = pageCapacity(theme, document.layout);
  const pages: ReportPage[] = [];
  if (coverPages > 0) {
    pages.push({
      number: 1,
      kind: "cover",
      blocks: [],
      capacity,
      numbered: false,
    });
  }
  for (let index = 0; index < tocPages; index += 1) {
    pages.push({
      number: pages.length + 1,
      kind: "toc",
      blocks: [],
      capacity,
      numbered: true,
    });
  }
  for (const page of result.pages) {
    pages.push({
      number: pages.length + 1,
      kind: page.kind,
      blocks: page.blocks,
      capacity: page.capacity,
      numbered: true,
    });
  }
  const sectionPages: Record<string, number> = {};
  for (const [sectionId, page] of Object.entries(result.sectionPages)) {
    sectionPages[sectionId] = offset + page;
  }
  return {
    themeId: theme.id,
    pages,
    toc: entries,
    sectionPages,
    capacityLines: capacity,
    totalLines: result.totalLines,
    overflow: result.overflow,
  };
}

export function paginationChecksum(pagination: Pagination): string {
  const text = JSON.stringify(pagination);
  let hash = 2166136261;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function documentPolicy(document: ReportDocument): {
  widowLines: number;
  orphanLines: number;
} {
  return {
    widowLines: document.widowLines || DEFAULT_WIDOW_LINES,
    orphanLines: document.orphanLines || DEFAULT_ORPHAN_LINES,
  };
}
