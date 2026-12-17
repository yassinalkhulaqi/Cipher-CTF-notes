/**
 * Self-contained Markdown, HTML and plain-text exporters.
 *
 * Every user-supplied string passes through an escaper before it reaches the
 * output: Markdown punctuation is backslash-escaped, HTML is entity-escaped in
 * both text and attributes, and the plain-text renderer emits no markup at all.
 * The HTML exporter embeds its stylesheet from validated theme tokens only, so
 * it never references an external asset.
 */

import { bodyWidthChars } from "./measure";
import {
  coverPage,
  type ExportFormat,
  type ReportBlock,
  type ReportDocument,
  type ReportPage,
  type Theme,
  type TocEntry,
  type Pagination,
} from "./types";
import { themeCssVariables } from "./theme";

export const MAX_TEXT_WIDTH = 100;
export const MIN_TEXT_WIDTH = 24;
export const CODE_INDENT = "  ";
export const QUOTE_PREFIX = "> ";

const MARKDOWN_SPECIALS = new Set("\\`*_{}[]()#+-.!|>~<".split(""));

export function escapeMarkdown(text: string): string {
  return [...text]
    .map((char) => (MARKDOWN_SPECIALS.has(char) ? `\\${char}` : char))
    .join("");
}

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function codeFence(code: string): string {
  const runs = code.match(/`+/g) ?? [];
  const longest = runs.reduce((best, run) => Math.max(best, run.length), 0);
  return "`".repeat(Math.max(3, longest + 1));
}

export function slugify(text: string): string {
  const cleaned = text
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return cleaned.length > 0 ? cleaned : "section";
}

export function pageAnchor(sectionId: string): string {
  return `section-${sectionId}`;
}

function imageMeta(block: Extract<ReportBlock, { kind: "image" }>): string {
  const dimensions =
    block.widthPx > 0 && block.heightPx > 0
      ? `${block.widthPx}x${block.heightPx}`
      : "size unknown";
  return `${block.mime} - ${dimensions}`;
}

export function renderBlockMarkdown(
  block: ReportBlock,
  levelOffset = 0,
): string {
  switch (block.kind) {
    case "heading": {
      const level = Math.min(6, Math.max(1, block.level + levelOffset));
      return `${"#".repeat(level)} ${escapeMarkdown(block.text)}`;
    }
    case "paragraph":
      return escapeMarkdown(block.text);
    case "code": {
      const fence = codeFence(block.code);
      const caption =
        block.caption.length > 0
          ? `*${escapeMarkdown(block.caption)}*\n\n`
          : "";
      return `${caption}${fence}${block.language}\n${block.code}\n${fence}`;
    }
    case "table": {
      const lines: string[] = [];
      if (block.caption) lines.push(`*${escapeMarkdown(block.caption)}*`, "");
      lines.push(
        `| ${block.columns.map((column) => escapeMarkdown(column)).join(" | ")} |`,
      );
      lines.push(`| ${block.columns.map(() => "---").join(" | ")} |`);
      for (const row of block.rows) {
        lines.push(
          `| ${row.map((cell) => escapeMarkdown(cell)).join(" | ")} |`,
        );
      }
      return lines.join("\n");
    }
    case "image": {
      const lines = [
        `**Image:** ${escapeMarkdown(block.alt)}`,
        `\`${block.mime}\` - ${imageMeta(block)}`,
      ];
      if (block.caption) lines.push(`*${escapeMarkdown(block.caption)}*`);
      return lines.join("\n");
    }
    case "findings": {
      const lines = [`### ${escapeMarkdown(block.title)}`, ""];
      lines.push("| Severity | CVSS | Finding | Status |");
      lines.push("| --- | --- | --- | --- |");
      for (const finding of block.findings) {
        const title =
          finding.summary.length > 0
            ? `${escapeMarkdown(finding.title)} - ${escapeMarkdown(finding.summary)}`
            : escapeMarkdown(finding.title);
        lines.push(
          `| ${escapeMarkdown(finding.severity.toUpperCase())} | ${finding.cvss.toFixed(1)} | ${title} | ${escapeMarkdown(finding.status)} |`,
        );
      }
      if (block.caption) lines.push("", `*${escapeMarkdown(block.caption)}*`);
      return lines.join("\n");
    }
    case "quote": {
      let quoted = block.text
        .split(/\r?\n/)
        .map((line) => `> ${escapeMarkdown(line)}`)
        .join("\n");
      if (block.attribution) {
        quoted += `\n> -- ${escapeMarkdown(block.attribution)}`;
      }
      return quoted;
    }
    case "list":
      return block.items
        .map(
          (item, index) =>
            `${block.ordered ? `${index + 1}.` : "-"} ${escapeMarkdown(item)}`,
        )
        .join("\n");
    case "page_break":
      return `<!-- page-break${block.label ? ` ${escapeMarkdown(block.label)}` : ""} -->`;
    case "divider":
      return "---";
  }
}

export function renderBlockHtml(block: ReportBlock, anchor = ""): string {
  switch (block.kind) {
    case "heading": {
      const level = Math.min(6, Math.max(1, block.level + 1));
      const id = anchor ? ` id="${escapeHtml(anchor)}"` : "";
      return `<h${level} class="rs-heading rs-heading--${level}"${id}>${escapeHtml(block.text)}</h${level}>`;
    }
    case "paragraph":
      return `<p class="rs-paragraph rs-align-${block.align}">${escapeHtml(block.text)}</p>`;
    case "code": {
      const caption = block.caption
        ? `<figcaption>${escapeHtml(block.caption)}</figcaption>`
        : "";
      return `<figure class="rs-code">${caption}<pre><code class="language-${escapeHtml(block.language || "text")}">${escapeHtml(block.code)}</code></pre></figure>`;
    }
    case "table": {
      const caption = block.caption
        ? `<caption>${escapeHtml(block.caption)}</caption>`
        : "";
      const head = block.columns
        .map((column) => `<th scope="col">${escapeHtml(column)}</th>`)
        .join("");
      const body = block.rows
        .map(
          (row) =>
            `<tr>${row.map((cell) => `<td>${escapeHtml(cell)}</td>`).join("")}</tr>`,
        )
        .join("");
      return `<table class="rs-table">${caption}<thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
    }
    case "image": {
      const caption = block.caption
        ? `<figcaption>${escapeHtml(block.caption)}</figcaption>`
        : "";
      return `<figure class="rs-image" role="img" aria-label="${escapeHtml(block.alt)}"><div class="rs-image-placeholder" aria-hidden="true"><span class="rs-image-alt">${escapeHtml(block.alt)}</span><span class="rs-image-meta">${escapeHtml(imageMeta(block))}</span></div>${caption}</figure>`;
    }
    case "findings": {
      const rows = block.findings
        .map(
          (finding) =>
            `<tr><td><span class="rs-severity rs-severity--${finding.severity}">${escapeHtml(finding.severity.toUpperCase())}</span></td><td>${finding.cvss.toFixed(1)}</td><td><strong>${escapeHtml(finding.title)}</strong>${finding.summary ? `: ${escapeHtml(finding.summary)}` : ""}</td><td>${escapeHtml(finding.status)}</td></tr>`,
        )
        .join("");
      return `<section class="rs-findings"><h3>${escapeHtml(block.title)}</h3><table class="rs-table rs-findings-table"><thead><tr><th scope="col">Severity</th><th scope="col">CVSS</th><th scope="col">Finding</th><th scope="col">Status</th></tr></thead><tbody>${rows}</tbody></table></section>`;
    }
    case "quote": {
      const attribution = block.attribution
        ? `<footer>${escapeHtml(block.attribution)}</footer>`
        : "";
      return `<blockquote class="rs-quote"><p>${escapeHtml(block.text)}</p>${attribution}</blockquote>`;
    }
    case "list": {
      const tag = block.ordered ? "ol" : "ul";
      const items = block.items
        .map((item) => `<li>${escapeHtml(item)}</li>`)
        .join("");
      return `<${tag} class="rs-list">${items}</${tag}>`;
    }
    case "page_break":
      return `<div class="rs-page-break" role="separator" aria-label="${escapeHtml(block.label || "Page break")}"></div>`;
    case "divider":
      return '<hr class="rs-divider">';
  }
}

export function renderBlockText(block: ReportBlock, width = 80): string[] {
  const limit = Math.max(MIN_TEXT_WIDTH, width);
  switch (block.kind) {
    case "heading": {
      const title =
        block.level === 1 ? block.text.trim().toUpperCase() : block.text.trim();
      const lines = wrapPlain(title, limit);
      const underline = block.level === 1 ? "=" : block.level === 2 ? "-" : "~";
      lines.push(underline.repeat(Math.min(limit, Math.max(4, title.length))));
      return lines;
    }
    case "paragraph":
      return wrapPlain(block.text, limit);
    case "code": {
      const lines: string[] = [];
      if (block.caption) lines.push(...wrapPlain(block.caption, limit));
      for (const line of block.code.split(/\r?\n/)) {
        for (
          let index = 0;
          index < line.length || index === 0;
          index += limit - CODE_INDENT.length
        ) {
          lines.push(
            CODE_INDENT + line.slice(index, index + limit - CODE_INDENT.length),
          );
        }
      }
      return lines;
    }
    case "table": {
      const widths = columnWidths(block.columns, block.rows, limit);
      const lines: string[] = [];
      if (block.caption) lines.push(...wrapPlain(block.caption, limit));
      lines.push(
        block.columns
          .map((column, index) => column.padEnd(widths[index]))
          .join(" | "),
      );
      lines.push(widths.map((value) => "-".repeat(value)).join("-+-"));
      for (const row of block.rows) {
        const wrapped = row.map((cell, index) =>
          wrapPlain(cell, widths[index]),
        );
        const height = Math.max(1, ...wrapped.map((cell) => cell.length));
        for (let offset = 0; offset < height; offset += 1) {
          lines.push(
            wrapped
              .map((cell, index) => (cell[offset] ?? "").padEnd(widths[index]))
              .join(" | ")
              .trimEnd(),
          );
        }
      }
      return lines;
    }
    case "image": {
      const boxWidth = Math.min(limit, 60);
      const inner = boxWidth - 4;
      const border = `+${"-".repeat(boxWidth - 2)}+`;
      const rows = [border, `| ${"[image]".padEnd(inner)} |`];
      for (const line of wrapPlain(block.alt, inner)) {
        rows.push(`| ${line.padEnd(inner)} |`);
      }
      for (const line of wrapPlain(imageMeta(block), inner)) {
        rows.push(`| ${line.padEnd(inner)} |`);
      }
      rows.push(border);
      if (block.caption) rows.push(...wrapPlain(block.caption, limit));
      return rows;
    }
    case "findings": {
      const lines: string[] = [...wrapPlain(block.title.toUpperCase(), limit)];
      for (const finding of block.findings) {
        lines.push(
          ...wrapPlain(
            `[${finding.severity.toUpperCase()}] ${finding.cvss.toFixed(1)} ${finding.title} (${finding.status})`,
            limit,
          ),
        );
        if (finding.summary) {
          lines.push(
            ...wrapPlain(finding.summary, limit - 2).map((line) => `  ${line}`),
          );
        }
      }
      if (block.caption) lines.push(...wrapPlain(block.caption, limit));
      return lines;
    }
    case "quote": {
      const lines = wrapPlain(block.text, limit - 2).map(
        (line) => `${QUOTE_PREFIX}${line}`,
      );
      if (block.attribution)
        lines.push(`${QUOTE_PREFIX}-- ${block.attribution}`);
      return lines;
    }
    case "list": {
      const lines: string[] = [];
      block.items.forEach((item, index) => {
        const marker = block.ordered ? `${index + 1}.` : "-";
        const wrapped = wrapPlain(item, Math.max(4, limit - marker.length - 1));
        lines.push(`${marker} ${wrapped[0] ?? ""}`);
        for (const line of wrapped.slice(1)) {
          lines.push(`${" ".repeat(marker.length + 1)}${line}`);
        }
      });
      return lines;
    }
    case "page_break":
      return [`-- page break${block.label ? `: ${block.label}` : ""} --`];
    case "divider":
      return ["-".repeat(Math.min(limit, 40))];
  }
}

export function wrapPlain(text: string, width: number): string[] {
  const limit = Math.max(1, Math.floor(width));
  const lines: string[] = [];
  for (const rawLine of text.split(/\r?\n/)) {
    if (rawLine.trim().length === 0) {
      lines.push("");
      continue;
    }
    let current = "";
    for (const word of rawLine
      .split(/\s+/)
      .filter((entry) => entry.length > 0)) {
      if (current.length === 0) {
        current = word;
      } else if (current.length + 1 + word.length <= limit) {
        current = `${current} ${word}`;
      } else {
        lines.push(current);
        current = word;
      }
    }
    if (current.length > 0) lines.push(current);
  }
  const result: string[] = [];
  for (const line of lines) {
    if (line.length <= limit) {
      result.push(line);
    } else {
      for (let index = 0; index < line.length; index += limit) {
        result.push(line.slice(index, index + limit));
      }
    }
  }
  return result.length === 0 ? [""] : result;
}

function columnWidths(
  columns: readonly string[],
  rows: readonly (readonly string[])[],
  budget: number,
): number[] {
  const desired = columns.map((column) => Math.max(3, column.length));
  rows.forEach((row) => {
    row.slice(0, columns.length).forEach((cell, index) => {
      desired[index] = Math.max(desired[index], cell.length);
    });
  });
  const available = Math.max(
    columns.length * 3,
    budget - 3 * (columns.length - 1),
  );
  const total = desired.reduce((sum, value) => sum + value, 0);
  if (total <= available) return desired;
  const widths = desired.map((value) =>
    Math.max(3, Math.floor((value * available) / total)),
  );
  while (widths.reduce((sum, value) => sum + value, 0) > available) {
    const widest = widths.indexOf(Math.max(...widths));
    if (widths[widest] <= 3) break;
    widths[widest] -= 1;
  }
  return widths;
}

function tocMarkdown(entries: readonly TocEntry[]): string[] {
  if (entries.length === 0) return [];
  const lines = ["## Contents", ""];
  for (const entry of entries) {
    const indent = "  ".repeat(entry.level - 1);
    const label = `${indent}${escapeMarkdown(entry.title)}`;
    const dots = Math.max(
      2,
      72 - indent.length - entry.title.length - String(entry.page).length,
    );
    lines.push(`${label} ${".".repeat(dots)} ${entry.page}`);
  }
  return lines;
}

function tocHtml(entries: readonly TocEntry[]): string {
  if (entries.length === 0) return "";
  const rows = entries
    .map(
      (entry) =>
        `<li class="rs-toc-level-${entry.level}"><a href="#${escapeHtml(pageAnchor(entry.sectionId))}">${escapeHtml(entry.title)}</a><span class="rs-toc-leader" aria-hidden="true"></span><span class="rs-toc-page">${entry.page}</span></li>`,
    )
    .join("");
  return `<nav class="rs-toc" aria-label="Table of contents"><h2>Contents</h2><ol>${rows}</ol></nav>`;
}

function tocText(entries: readonly TocEntry[], width: number): string[] {
  if (entries.length === 0) return [];
  const lines = ["CONTENTS", "=".repeat(Math.min(width, 8))];
  for (const entry of entries) {
    const indent = "  ".repeat(entry.level - 1);
    const title = `${indent}${entry.title}`;
    const suffix = ` ${entry.page}`;
    const dots = Math.max(2, width - title.length - suffix.length);
    lines.push(`${title} ${".".repeat(dots)}${suffix}`);
  }
  return lines;
}

export function renderMarkdown(
  document: ReportDocument,
  pagination?: Pagination,
): string {
  const lines: string[] = [];
  if (document.includeCover) {
    const cover = coverPage(document);
    lines.push(`# ${escapeMarkdown(cover.title)}`);
    if (cover.subtitle) lines.push(`*${escapeMarkdown(cover.subtitle)}*`);
    for (const [label, value] of [
      ["Author", cover.author],
      ["Organization", cover.organization],
      ["Classification", cover.classification],
      ["Date", cover.dateLabel],
    ] as const) {
      if (value) lines.push(`- ${label}: ${escapeMarkdown(value)}`);
    }
    lines.push("");
  }
  if (document.includeToc && pagination) {
    lines.push(...tocMarkdown(pagination.toc), "");
  }
  const renderSections = (
    sections: readonly (typeof document.sections)[number][],
    appendix: boolean,
  ): void => {
    for (const section of sections) {
      const page = pagination?.sectionPages[section.id];
      if (page !== undefined) lines.push(`<!-- page ${page} -->`);
      const headingLevel = appendix
        ? Math.max(1, Math.min(6, section.level))
        : section.level;
      lines.push(
        `${"#".repeat(headingLevel)} ${escapeMarkdown(section.title)}`,
        "",
      );
      for (const block of section.blocks) {
        const rendered = renderBlockMarkdown(block, section.level);
        if (rendered) lines.push(rendered, "");
      }
    }
  };
  renderSections(document.sections, false);
  if (document.appendix.length > 0) {
    lines.push(`# ${escapeMarkdown(document.appendixTitle)}`, "");
    renderSections(document.appendix, true);
  }
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}

export function themeStylesheet(theme: Theme): string {
  const variables = Object.entries(themeCssVariables(theme))
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([name, value]) => `  ${name}: ${value};`)
    .join("\n");
  return `:root {\n${variables}\n}\n`;
}

export function renderHtml(
  document: ReportDocument,
  theme: Theme,
  pagination?: Pagination,
): string {
  const chunks: string[] = [
    "<!DOCTYPE html>",
    '<html lang="en">',
    "<head>",
    '<meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    `<title>${escapeHtml(document.title)}</title>`,
    `<style>${themeStylesheet(theme)}</style>`,
    "</head>",
    '<body class="rs-export">',
    '<main class="rs-document">',
  ];
  if (document.includeCover) {
    const cover = coverPage(document);
    const meta = [
      ["Author", cover.author],
      ["Organization", cover.organization],
      ["Date", cover.dateLabel],
    ]
      .filter(([, value]) => value)
      .map(
        ([label, value]) =>
          `<dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd>`,
      )
      .join("");
    chunks.push(
      `<section class="rs-cover" aria-label="Cover page"><h1 class="rs-cover-title">${escapeHtml(cover.title)}</h1>${cover.subtitle ? `<p class="rs-cover-subtitle">${escapeHtml(cover.subtitle)}</p>` : ""}${cover.classification ? `<p class="rs-cover-classification">${escapeHtml(cover.classification)}</p>` : ""}<dl class="rs-cover-meta">${meta}</dl></section>`,
    );
  }
  if (document.includeToc && pagination) {
    chunks.push(tocHtml(pagination.toc));
  }
  const renderPage = (page: ReportPage): string => {
    const header = document.layout.showHeader
      ? `<header class="rs-page-header"><span>${escapeHtml(document.layout.headerText || document.title)}</span><span>${escapeHtml(document.organization)}</span></header>`
      : "";
    const number =
      document.layout.pageNumbers && page.numbered ? String(page.number) : "";
    const footer = document.layout.showFooter
      ? `<footer class="rs-page-footer"><span>${escapeHtml(document.layout.footerText || document.classification)}</span><span>${number}</span></footer>`
      : "";
    const body = page.blocks
      .map((placed) => {
        if (placed.part > 1) {
          return `<p class="rs-continuation" data-block="${escapeHtml(placed.blockId)}">(continued)</p>`;
        }
        const section = [...document.sections, ...document.appendix].find(
          (entry) => entry.id === placed.sectionId,
        );
        const block = section?.blocks.find(
          (entry) => entry.blockId === placed.blockId,
        );
        const heading =
          placed.blockId === `section-title-${placed.sectionId}` && section
            ? `<h${Math.min(6, section.level + 1)} class="rs-heading" id="${escapeHtml(pageAnchor(section.id))}">${escapeHtml(section.title)}</h${Math.min(6, section.level + 1)}>`
            : null;
        if (heading !== null) return heading;
        return block ? renderBlockHtml(block) : "";
      })
      .filter((entry) => entry.length > 0)
      .join("");
    return `<section class="rs-page rs-page--${page.kind}" id="page-${page.number}" aria-label="Page ${page.number}">${header}${body}${footer}</section>`;
  };
  if (pagination) {
    for (const page of pagination.pages) {
      if (page.kind === "cover" || page.kind === "toc") continue;
      chunks.push(renderPage(page));
    }
  }
  chunks.push("</main>", "</body>", "</html>");
  return `${chunks.join("\n")}\n`;
}

export function renderText(
  document: ReportDocument,
  theme: Theme,
  pagination?: Pagination,
): string {
  const width = Math.min(
    MAX_TEXT_WIDTH,
    Math.max(MIN_TEXT_WIDTH, bodyWidthChars(theme, document.layout)),
  );
  const lines: string[] = [];
  if (document.includeCover) {
    const cover = coverPage(document);
    lines.push(
      cover.title.toUpperCase(),
      "=".repeat(Math.min(width, Math.max(8, cover.title.length))),
    );
    for (const value of [
      cover.subtitle,
      cover.organization,
      cover.author,
      cover.dateLabel,
    ]) {
      if (value) lines.push(value);
    }
    if (cover.classification) lines.push(`[${cover.classification}]`);
    lines.push("");
  }
  if (document.includeToc && pagination) {
    lines.push(...tocText(pagination.toc, width), "");
  }
  const sections = [...document.sections, ...document.appendix];
  for (const section of sections) {
    const page = pagination?.sectionPages[section.id];
    if (page !== undefined) {
      lines.push(`-- page ${page} ${"-".repeat(Math.max(4, width - 12))}`);
    }
    lines.push(
      ...renderBlockText(
        {
          blockId: `section-title-${section.id}`,
          kind: "heading",
          text: section.title,
          level: section.level,
        },
        width,
      ),
    );
    for (const block of section.blocks) {
      lines.push(...renderBlockText(block, width));
    }
    lines.push("");
  }
  return `${lines.join("\n").replace(/\n+$/, "")}\n`;
}

export function renderExport(
  document: ReportDocument,
  theme: Theme,
  format: ExportFormat,
  pagination?: Pagination,
): string {
  if (format === "markdown") return renderMarkdown(document, pagination);
  if (format === "html") return renderHtml(document, theme, pagination);
  return renderText(document, theme, pagination);
}
