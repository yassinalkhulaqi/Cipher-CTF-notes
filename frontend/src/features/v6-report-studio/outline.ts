/**
 * Outline tree helpers for the report designer.
 *
 * The tree is derived from document sections (content first, appendix last)
 * and nested by heading level. Expansion state is a plain set of section ids so
 * the tree stays a pure projection of state.
 */

import { type ReportDocument, type Section } from "./types";

export interface OutlineNode {
  readonly sectionId: string;
  readonly title: string;
  readonly level: number;
  readonly blockCount: number;
  readonly appendix: boolean;
  readonly children: readonly OutlineNode[];
}

export interface FlatOutlineEntry {
  readonly sectionId: string;
  readonly title: string;
  readonly level: number;
  readonly depth: number;
  readonly blockCount: number;
  readonly appendix: boolean;
  readonly hasChildren: boolean;
  readonly expanded: boolean;
}

export function buildOutline(document: ReportDocument): OutlineNode[] {
  const roots: OutlineNode[] = [];
  const stack: { level: number; node: MutableNode }[] = [];
  const entries: { section: Section; appendix: boolean }[] = [
    ...document.sections.map((section) => ({ section, appendix: false })),
    ...document.appendix.map((section) => ({ section, appendix: true })),
  ];
  for (const { section, appendix } of entries) {
    const node: MutableNode = {
      sectionId: section.id,
      title: section.title,
      level: section.level,
      blockCount: section.blocks.length,
      appendix,
      children: [],
    };
    while (stack.length > 0 && stack[stack.length - 1].level >= node.level) {
      stack.pop();
    }
    if (stack.length > 0) {
      stack[stack.length - 1].node.children.push(node);
    } else {
      roots.push(node);
    }
    stack.push({ level: node.level, node });
  }
  return roots;
}

interface MutableNode {
  sectionId: string;
  title: string;
  level: number;
  blockCount: number;
  appendix: boolean;
  children: MutableNode[];
}

export function flattenOutline(
  nodes: readonly OutlineNode[],
  expanded: ReadonlySet<string>,
  depth = 0,
): FlatOutlineEntry[] {
  const result: FlatOutlineEntry[] = [];
  for (const node of nodes) {
    const isExpanded = expanded.has(node.sectionId);
    result.push({
      sectionId: node.sectionId,
      title: node.title,
      level: node.level,
      depth,
      blockCount: node.blockCount,
      appendix: node.appendix,
      hasChildren: node.children.length > 0,
      expanded: isExpanded,
    });
    if (isExpanded && node.children.length > 0) {
      result.push(...flattenOutline(node.children, expanded, depth + 1));
    }
  }
  return result;
}

export function collectSectionIds(nodes: readonly OutlineNode[]): string[] {
  const ids: string[] = [];
  for (const node of nodes) {
    ids.push(node.sectionId);
    ids.push(...collectSectionIds(node.children));
  }
  return ids;
}

export function expandAll(nodes: readonly OutlineNode[]): Set<string> {
  return new Set(collectSectionIds(nodes));
}

export function siblingIds(
  nodes: readonly OutlineNode[],
  sectionId: string,
): string[] {
  for (const node of nodes) {
    if (node.sectionId === sectionId) {
      return nodes.map((entry) => entry.sectionId);
    }
    const nested = siblingIds(node.children, sectionId);
    if (nested.length > 0) return nested;
  }
  return [];
}

export function outlineStats(document: ReportDocument): {
  sections: number;
  blocks: number;
  appendixSections: number;
  deepestLevel: number;
} {
  const sections = [...document.sections, ...document.appendix];
  return {
    sections: sections.length,
    blocks: sections.reduce(
      (total, section) => total + section.blocks.length,
      0,
    ),
    appendixSections: document.appendix.length,
    deepestLevel: sections.reduce(
      (deepest, section) => Math.max(deepest, section.level),
      1,
    ),
  };
}

export function visibleOutlineIds(
  document: ReportDocument,
  expanded: ReadonlySet<string>,
): string[] {
  return flattenOutline(buildOutline(document), expanded).map(
    (entry) => entry.sectionId,
  );
}
